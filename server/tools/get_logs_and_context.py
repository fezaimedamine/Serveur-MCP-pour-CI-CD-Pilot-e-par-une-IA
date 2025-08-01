
import re
import base64
from typing import List

from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from ..shared.github_request import make_github_request
from ..shared.llm_client import client

# Configuration
MAX_FILE_SIZE = 1024 * 1024  # 1MB
API_TIMEOUT = 30.0
MAX_RETRIES = 3
RETRY_DELAY = 2

# Patterns d'erreurs pour différents langages

ERROR_PATTERNS = {
    # Langages Web
    'python': r'File "(.*?)", line (\d+)',
    'javascript': r'at (.*?):(\d+):(\d+)',
    'typescript': r'(?:at (.*?):(\d+):(\d+)|error TS\d+: (.*?) \((\d+),(\d+)\)|.*?\.ts\((\d+),(\d+)\):)',
    'html': r'at (.*?\.html):(\d+)',  # erreurs avec trace dans un fichier HTML
    'css': r'at (.*?\.css):(\d+)',
    'scss': r'at (.*?\.scss):(\d+)',
    'php': r'in (.*?\.php) on line (\d+)',
    
    # Mobile (React Native, Flutter, Android, iOS)
    'dart': r'(.*?\.dart):(\d+):(\d+)',  # Flutter
    'kotlin': r'at (.*?\.kt):(\d+)',     # Android
    'java': r'at (.*?)\((.*?):(\d+)\)',  # Android/iOS
    'swift': r'(.*?\.swift):(\d+):(\d+)', # iOS
    
    # DevOps / Containers / Infrastructure
    'dockerfile': r'(Dockerfile)(?::|: line )(\d+)',
    'yaml': r'(.*?\.ya?ml):(\d+)(?::(\d+))?',  # docker-compose, GitHub Actions, Kubernetes
    'json': r'(.*?\.json):(\d+)(?::(\d+))?',   # config.json, package.json
    
    # CLI / Generic logs
    'bash': r'(.*?\.sh): line (\d+)',
    'makefile': r'(Makefile):(\d+)',
    
    # Autres langages compilés
    'golang': r'(.*?):(\d+):(\d+):',
    'rust': r'error.*?--> (.*?):(\d+):(\d+)',
    
    # Fallback générique
    'generic': r'(error|Error|ERROR).*?in (.*?) at line (\d+)'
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
                elif language in ['javascript','typescript', 'java', 'golang', 'rust','html','css','scss','php',
                                  'dart', 'kotlin', 'swift', 'dockerfile', 'yaml', 'json', 'bash', 'makefile', 'golang', 'rust','generic']:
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
        response = await make_github_request("GET",file_url, headers)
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
            model="deepseek/deepseek-chat-v3-0324:free",
            messages=[
                {"role": "system", "content": "You are a helpful assistant for summerazing logs errors and return :"
                "1. Error descriptions with exact technical details"
                "2. Full file paths mentioned in errors"},
                {"role": "user", "content": f"Summeraze the following logs for errors and context:\n\n{content} and give the exact name of files in logs is equal to ci_cd.yaml"}
            ],
            max_tokens=1500,
            temperature=0.5
        )
        
        return response.choices[0].message.content.strip()
    except Exception as e:
        return f"Error generating summary: {str(e)}"


async def get_logs_and_contextt(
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
        response = await make_github_request("GET",logs_url, headers)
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

