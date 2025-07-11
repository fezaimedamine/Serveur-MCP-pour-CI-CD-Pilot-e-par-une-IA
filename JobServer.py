import httpx
from mcp.server.fastmcp import FastMCP
import zipfile, io, re, os
import base64
import asyncio
from typing import Dict, List, Optional

from openai import OpenAI
mcp = FastMCP("ci_cd")
client = OpenAI()

# Configuration
MAX_FILE_SIZE = 1024 * 1024  # 1MB
API_TIMEOUT = 30.0
MAX_RETRIES = 3
RETRY_DELAY = 2

# Patterns d'erreurs pour différents langages
ERROR_PATTERNS = {
    'python': r'File "(.*?)", line (\d+)',
    'javascript': r'at (.*?):(\d+):(\d+)',
    'java': r'at (.*?)\((.*?):(\d+)\)',
    'golang': r'(.*?):(\d+):(\d+):',
    'rust': r'error.*?--> (.*?):(\d+):(\d+)',
    'generic': r'(error|Error|ERROR).*?in (.*?) at line (\d+)'
}

def detect_language_from_file(file_path: str) -> str:
    """Détecte le langage à partir de l'extension du fichier"""
    extensions = {
        '.py': 'python',
        '.js': 'javascript',
        '.ts': 'javascript',
        '.java': 'java',
        '.go': 'golang',
        '.rs': 'rust'
    }
    ext = os.path.splitext(file_path)[1].lower()
    return extensions.get(ext, 'generic')

async def make_github_request(url: str, headers: dict) -> httpx.Response:
    """Effectue une requête GitHub avec retry et gestion d'erreurs"""
    async with httpx.AsyncClient(timeout=API_TIMEOUT) as client:
        for attempt in range(MAX_RETRIES):
            try:
                response = await client.get(url, headers=headers)
                response.raise_for_status()
                return response
            except httpx.TimeoutException:
                if attempt == MAX_RETRIES - 1:
                    raise
                await asyncio.sleep(RETRY_DELAY ** attempt)
            except httpx.HTTPStatusError as e:
                if e.response.status_code == 429:  # Rate limit
                    if attempt == MAX_RETRIES - 1:
                        raise
                    await asyncio.sleep(RETRY_DELAY ** (attempt + 1))
                else:
                    raise

@mcp.tool()
async def get_github_job_status(
    owner: str,
    repo: str,
    workflow_id: str = None,
    run_id: str = None,
    job_id: str = None,
    job_name: str = None,
    token: str = None
) -> dict:
    """
    Récupère le statut d'un job de pipeline GitHub Actions.

    Args:
        owner: Propriétaire du dépôt
        repo: Nom du dépôt
        workflow_id: ID du workflow (optionnel)
        run_id: ID du run (optionnel)
        job_id: ID du job (requis)
        job_name: Nom du job (optionnel)
        token: Token d'accès GitHub

    Returns:
        dict: Informations détaillées du job
    """
    if not token:
        return {"error": "GitHub token is required", "status": "invalid_token"}
    
    if not job_id:
        return {"error": "job_id is required", "status": "invalid_parameters"}

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github.v3+json"
    }

    url = f"https://api.github.com/repos/{owner}/{repo}/actions/jobs/{job_id}"
    
    try:
        response = await make_github_request(url, headers)
        job_data = response.json()
        
        job_details = {
            "job_id": job_data.get("id"),
            "name": job_data.get("name"),
            "status": job_data.get("status"),
            "run_id": job_data.get("run_id", run_id),
            "workflow_id": workflow_id,
            "conclusion": job_data.get("conclusion"),
            "started_at": job_data.get("started_at"),
            "completed_at": job_data.get("completed_at"),
            "runner_name": job_data.get("runner_name"),
            "url": job_data.get("html_url")
        }
        return job_details
        
    except httpx.HTTPStatusError as e:
        return {
            "job_id": job_id,
            "status": "api_error",
            "conclusion": None,
            "workflow_id": workflow_id,
            "run_id": run_id,
            "error_details": f"HTTP error: {e.response.status_code} - {e.response.text}"
        }
    except Exception as e:
        return {
            "job_id": job_id,
            "status": "error",
            "conclusion": None,
            "run_id": run_id,
            "workflow_id": workflow_id,
            "error_details": str(e)
        }

async def extract_errors_from_logs(content: str, result: dict, owner: str, repo: str, ref: str, headers: dict):
    """Extrait les erreurs des logs avec contexte de code"""
    
    # Essayer tous les patterns d'erreurs
    for language, pattern in ERROR_PATTERNS.items():
        matches = re.finditer(pattern, content, re.MULTILINE)
        for match in matches:
            groups = match.groups()
            if len(groups) >= 2:
                if language == 'python':
                    file_path = groups[0]
                    line_num = int(groups[1])
                elif language in ['javascript', 'java', 'golang', 'rust']:
                    file_path = groups[0] if groups[0] else groups[1]
                    line_num = int(groups[1] if groups[1].isdigit() else groups[2])
                else:
                    continue

                error_line = get_error_line_around(content, match.end())
                context = await get_file_context_from_github(
                    owner, repo, file_path, line_num, ref, headers
                )
                result["errors"].append({
                    "file": file_path,
                    "line": line_num,
                    "language": language,
                    "message": error_line,
                    "code_context": context
                })

def determine_job_type(job_name: str) -> str:
    """Détermine le type de job à partir du nom"""
    if not job_name:
        return "unknown"
    
    name_lower = job_name.lower()
    if any(keyword in name_lower for keyword in ['build', 'compile', 'make']):
        return "build"
    elif any(keyword in name_lower for keyword in ['test', 'spec', 'pytest', 'junit']):
        return "test"
    elif any(keyword in name_lower for keyword in ['lint', 'style', 'format', 'check']):
        return "lint"
    elif any(keyword in name_lower for keyword in ['deploy', 'release', 'publish']):
        return "deploy"
    elif any(keyword in name_lower for keyword in ['security', 'scan', 'audit']):
        return "security"
    else:
        return "unknown"

def analyze_job_specific_errors(content: str, job_type: str) -> dict:
    """Analyse spécifique selon le type de job"""
    analysis = {"type": job_type, "issues": []}
    
    if job_type == "build":
        # Erreurs de compilation
        if re.search(r'compilation.*failed', content, re.IGNORECASE):
            analysis["issues"].append("Compilation failed")
        if re.search(r'dependency.*not found', content, re.IGNORECASE):
            analysis["issues"].append("Missing dependencies")
            
    elif job_type == "test":
        # Erreurs de tests
        failed_tests = re.findall(r'FAIL.*?(\w+Test.*)', content)
        if failed_tests:
            analysis["issues"].append(f"Failed tests: {', '.join(failed_tests[:5])}")
        
    elif job_type == "deploy":
        # Erreurs de déploiement
        if re.search(r'connection refused|timeout', content, re.IGNORECASE):
            analysis["issues"].append("Connection issues")
        if re.search(r'permission denied', content, re.IGNORECASE):
            analysis["issues"].append("Permission issues")
    
    return analysis

async def get_file_context_from_github(
    owner: str, 
    repo: str, 
    file_path: str, 
    line_num: int, 
    ref: str, 
    headers: dict,
    context_lines: int = 6
) -> List[str]:
    """Récupère le contexte de code depuis GitHub"""
    try:
        file_url = f"https://api.github.com/repos/{owner}/{repo}/contents/{file_path}?ref={ref}"
        response = await make_github_request(file_url, headers)
        file_data = response.json()

        # Vérification de la taille du fichier
        if file_data.get("size", 0) > MAX_FILE_SIZE:
            return ["File too large to process"]

        if file_data.get("encoding") == "base64":
            decoded = base64.b64decode(file_data["content"]).decode("utf-8", errors="ignore")
            code_lines = decoded.splitlines()
            # Extraction du contexte autour de la ligne d'erreur
            start = max(0, line_num - context_lines - 1)
            end = min(len(code_lines), line_num + context_lines)
            context = []
            for i in range(start, end):
                prefix = ">>> " if i == line_num - 1 else "    "
                context.append(f"{prefix}{i+1}: {code_lines[i]}")
            return context
        else:
            return ["Could not decode file content"]
            
    except Exception as e:
        return [f"Error fetching file context: {str(e)}"]

def get_error_line_around(text: str, start_index: int) -> str:
    """
    Retourne la ligne d'erreur suivante après une erreur détectée.
    Amélioré pour capturer différents types d'erreurs.
    """
    lines = text[start_index:].splitlines()
    
    # Chercher la ligne d'erreur la plus proche
    for i, line in enumerate(lines):
        line_stripped = line.strip()
        if line_stripped and not line_stripped.startswith(" "):
            # Vérifier si c'est une ligne d'erreur typique
            if any(keyword in line_stripped.lower() for keyword in 
                   ['error', 'exception', 'fail', 'traceback', 'assertion']):
                return line_stripped
            # Si c'est la première ligne non-indentée, la retourner
            if i < 3:  # Dans les 3 premières lignes
                return line_stripped
    
    return "Unknown error"

def get_summary_error(content: str) -> str:
    """
    Retourne un résumé des erreurs trouvées dans le contenu.
    Utilise OpenAI pour générer un résumé.
    """
    try:
        response=client.chat.completions.create(
            model="gpt-4",
            messages=[
                {"role": "system", "content": "You are a helpful assistant for summerazing logs errors."},
                {"role": "user", "content": f"Summeraze the following logs for errors and context:\n\n{content}"}
            ],
            max_tokens=1500,
            temperature=0.5
        )
        
        return response.choices[0].message.content.strip()
    except Exception as e:
        return f"Error generating summary: {str(e)}"

@mcp.tool()
async def get_logs_and_context(
    repo: str,
    owner: str,
    run_id: str,
    job_id: str,
    workflow_id: str,
    status: str,
    job_name: str = None,
    token: str = None,
    ref: str = "main"
) -> dict:
    """
    Récupère les logs d'un job et extrait les erreurs avec leur contexte de code.
    Version améliorée avec support multi-langages et gestion d'erreurs robuste.
    """
    if not token:
        return {"error": "GitHub token is required", "logs": None}

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github.v3+json"
    }

    logs_url = f"https://api.github.com/repos/{owner}/{repo}/actions/jobs/{job_id}/logs"
    result = {}

    try:
        # Récupération des logs
        response = await make_github_request(logs_url, headers)
        content = response.text
        result["raw"] = content
        result["summary"] = get_summary_error(content)
        result["errors"] = []
        result["job_info"] = {
            "job_id": job_id,
            "name": job_name,
            "status": status,
            "run_id": run_id,
            "workflow_id": workflow_id
        }

        # Analyse spécifique selon le type de job
        if job_name:
            job_type = determine_job_type(job_name)
            #c'est une optimisation du process pour chercher du context juste aux cas buil or test
            if job_type=="build" or job_type=="test":
                await extract_errors_from_logs(content, result, owner, repo, ref, headers)

            result["job_type"] = job_type
            result["specific_analysis"] = analyze_job_specific_errors(content, job_type)
        # Statistiques générales
        result["log_stats"] = {
            "total_lines": len(content.splitlines()),
            "error_count": content.lower().count('error'),
            "warning_count": content.lower().count('warning'),
            "size_bytes": len(content)
        }

    except Exception as e:
        return {
            "job_id": job_id,
            "logs": None,
            "error": str(e),
            "status": "error"
        }

    return {"logs": result}

