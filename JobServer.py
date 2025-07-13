import httpx
from mcp.server.fastmcp import FastMCP
import zipfile, io, re, os
import base64
import asyncio
from typing import Dict, List, Optional

from email.message import EmailMessage

import google.auth
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from openai import OpenAI
from .agent_gmail.agent_email import graph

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
    'typescript': r'(?:at (.*?):(\d+):(\d+)|error TS\d+: (.*?) \((\d+),(\d+)\)|.*?\.ts\((\d+),(\d+)\):)',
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
                elif language in ['javascript','typescript', 'java', 'golang', 'rust']:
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

def get_summary_errors(content: str) -> str:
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
    Retrieves the logs of a specific GitHub Actions job and extracts detailed error information
    along with the surrounding code context directly from GitHub.

    This tool supports multiple programming languages and performs job-type-specific analysis
    (e.g., build, test, deploy). For build and test jobs, it also fetches code context based on 
    the identified error locations in the logs.

    Args:
        repo (str): GitHub repository name.
        owner (str): Repository owner (username or organization).
        run_id (str): ID of the GitHub Actions workflow run.
        job_id (str): ID of the job within the workflow.
        workflow_id (str): ID of the GitHub Actions workflow.
        status (str): Status of the job ("success", "failure", etc.).
        job_name (str, optional): Name of the job (e.g., "build", "deploy").
        token (str, optional): GitHub Personal Access Token.
        ref (str, optional): Branch or commit SHA to fetch file context from (default is "main").

    Returns:
        dict: A dictionary with the following structure:
            - "logs": Full raw logs as a string.
            - "summary": A high-level summary of errors detected.
            - "errors": A list of detected errors with file path, line number,
                        programming language, error message, and code context.
            - "job_info": Metadata about the job (ID, name, type, etc.).
            - "specific_analysis": In-depth analysis based on the job type.
            - "log_stats": Basic statistics (number of lines, error count, size, etc.).

    Raises:
        Returns an "error" key in the dictionary if the GitHub API request fails or parsing encounters issues.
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
        result["summary"] = get_summary_errors(content)
        result["errors"] = []
        

        # Analyse spécifique selon le type de job
        if job_name:
            job_type = determine_job_type(job_name)
            result["job_info"] = {
            "job_id": job_id,
            "job_type": job_type,
            "name": job_name,
            "status": status,
            "run_id": run_id,
            "workflow_id": workflow_id
            }
            
            #c'est une optimisation du process pour chercher du context juste aux cas buil or test
            if job_type=="build" or job_type=="test":
                await extract_errors_from_logs(content, result, owner, repo, ref, headers)
            else:
                result["errors"].append({
                    "file": "N/A",
                    "line": "N/A",
                    "language": "N/A",
                    "message": "No specific errors found for this job type.",
                    "code_context": []
                })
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



@mcp.tool()
def definir_etapes_pour_corriger_erreurs(
    errors: List[Dict[str, str]],
    job_type: str,
    job_name: Optional[str] = None,
    job_id: Optional[str] = None,
    run_id: Optional[str] = None,
    workflow_id: Optional[str] = None,
    owner: Optional[str] = None,
    repo: Optional[str] = None,
    ref: Optional[str] = "main",
    token: Optional[str] = None,
) -> List[Dict[str, str]]:
    """
    Détermine les étapes à suivre pour corriger les erreurs détectées dans les logs d'un job.

    Args:
        errors (List[Dict[str, str]]): Liste des erreurs détectées, chaque erreur étant un dictionnaire
                                       error_description (str) : une discription finale d'erreur basé sur les informations réçus du tool get_logs_and_context.
        job_type (str): Type de job (e.g., "build", "test", "deploy").

    Returns:
        List[str]: Liste des étapes à suivre pour corriger les erreurs.
    """
    steps = []
    
    if not errors:
        return {"job_id": job_id,
            "job_name": job_name,
            "job_type": job_type,
            "run_id": run_id,
            "workflow_id": workflow_id,
            "owner": owner,
            "repo": repo,
            "ref": ref,
            "steps":["Aucune erreur détectée."]
            }
    
    i=0
    for error in errors:
        i+=1
        error_description = error.get("error_description", "Erreur non spécifiée")
        response=client.chat.completions.create(
            model="gpt-4",
            messages=[
                {"role": "system", "content": "You are a helpful assistant for providing steps to fix errors."},
                {"role": "user", "content": f"Given the error: {error_description}, provide steps to fix it."}
            ],
            max_tokens=1000,
            temperature=0.5
        )
        steps.append({"error_num":i,
                     "steps":response.choices[0].message.content.strip()
                     }
                    )
        
    # Ajouter des informations sur le job
        return {
            "job_id": job_id,
            "job_name": job_name,
            "job_type": job_type,
            "run_id": run_id,
            "workflow_id": workflow_id,
            "owner": owner,
            "repo": repo,
            "ref": ref,
            "steps": steps
        }

@mcp.tool()
def send_steps_and_recieved_conformation(
    steps: List[Dict[str, str]],
    job_id: Optional[str] = None,
    job_name: Optional[str] = None,
    job_type: Optional[str] = None,
    run_id: Optional[str] = None,
    workflow_id: Optional[str] = None,
    owner: Optional[str] = None,
    repo: Optional[str] = None,
    ref: Optional[str] = "main",
    send_email: Optional[str] = None,
    received_email: Optional[str] = None,
) -> Dict[str, str]:
    """
    Envoie les étapes de correction des erreurs à l'utilisateur.

    Args:
        steps (List[Dict[str, str]]): Liste des étapes à suivre pour corriger les erreurs.
        job_id (str, optional): ID du job.
        job_name (str, optional): Nom du job.
        job_type (str, optional): Type de job.
        run_id (str, optional): ID du run.
        workflow_id (str, optional): ID du workflow.
        owner (str, optional): Propriétaire du dépôt.
        repo (str, optional): Nom du dépôt.
        ref (str, optional): Référence du dépôt.

    Returns:
        dict: Dictionnaire contenant les étapes à suivre et les informations sur le job.
    """
    if not steps:
        return {"error": "No steps provided", "status": "invalid_parameters"}
    
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/vnd.github.v3+json"
    }

    #je veux créer un agent ia qui permet d'envoyer des emails au developpeurs pour les aider à corriger les erreur 
    if send_email and received_email:
        #je veux créer un graphe avec langgraph pour créer un agent qui envoie des emails et recevoir la confirmation d'une réception
        try:
            input_state = {
            "steps": steps,
            "send_email": send_email,
            "received_email": received_email,
            "job_id": job_id or "",
            "workflow_id": workflow_id or "",
            "run_id": run_id or "",
            "object_mail": "",
            "email_body": ""
            }
            output_state = graph.run(input_state)

            return {
                "job_id": job_id,
                "job_name": job_name,
                "job_type": job_type,
                "run_id": run_id,
                "workflow_id": workflow_id,
                "owner": owner,
                "repo": repo,
                "ref": ref,
                "steps": steps,
                "output": output_state
            }
        except Exception as e:
            return {
                "error": str(e),
                "status": "error"
            }

    else:
        return {
            "error": "send_email and received_email are required",
            "status": "invalid_parameters"
        }

    

@mcp.tool()
def fix_errors(
    coorection:str,
    job_id: Optional[str] = None,
    run_id: Optional[str] = None,
    workflow_id: Optional[str] = None,
    owner: Optional[str] = None,
    repo: Optional[str] = None,
    ref: Optional[str] = "main",
    token: Optional[str] = None,

)-> Dict[str, str]:
    """
    Corrige les erreurs détectées dans les logs d'un job.

    Args:
        coorection (str): Correction à appliquer.
        job_id (str, optional): ID du job.
        run_id (str, optional): ID du run.
        workflow_id (str, optional): ID du workflow.
        owner (str, optional): Propriétaire du dépôt.
        repo (str, optional): Nom du dépôt.
        ref (str, optional): Référence du dépôt.

    Returns:
        dict: Dictionnaire contenant le statut de la correction et les informations sur le job.
    """
    if not token:
        return {"error": "GitHub token is required", "status": "invalid_token"}
    
    # Ici vous pouvez implémenter la logique pour appliquer la correction
    # Par exemple, envoyer une requête à l'API GitHub pour mettre à jour un fichier

    
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github.v3+json"
    }


    try:
        # Exemple de mise à jour d'un fichier avec la correction
        pass 
    
    except Exception as e:
        return {
            "job_id": job_id,
            "run_id": run_id,
            "workflow_id": workflow_id,
            "owner": owner,
            "repo": repo,
            "ref": ref,
            "status": "error",
            "error_details": str(e)
        }
    