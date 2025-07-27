import httpx
import os
from ..shared.github_request import make_github_request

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


async def get_github_job_statust(
    owner: str,
    repo: str,
    workflow_id: str = None,
    run_id: str = None,
    job_id: str = None,
    job_name: str = None,
    token: str = None
) -> dict:
    """
    Retrieves the status of a GitHub Actions pipeline job.

    Args:
    owner: Repository owner
    repo: Repository name
    workflow_id: Workflow ID (optional)
    run_id: Run ID (optional)
    job_id: Job ID (required)
    job_name: Job name (optional)
    token: GitHub access token

    Returns:
    dict: Detailed job information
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
        response = await make_github_request("GET",url, headers)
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
