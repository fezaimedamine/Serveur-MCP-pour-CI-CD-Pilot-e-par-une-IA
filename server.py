import httpx
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("ci_cd")

@mcp.tool()
async def get_github_pipeline_status(owner: str, repo: str, workflow_id: str = None, run_id: str = None, token: str = None) -> dict:
    """
Fetches the status of a GitHub pipeline (workflow run) and returns a structured response.

Args:
    owner: Repository owner (organization or username)
    repo: Repository name
    workflow_id: Workflow ID (optional)
    run_id: Specific run ID (optional)
    token: GitHub personal access token

Returns:
    dict: Structured response in the format:
    {
        "status": "success|failed|pending",
        "errors": int,
        "jobs": list[str],
        "error_details": str (optional)
    }
"""
    headers = {
        "Authorization": f"token {token}",
        "Accept": "application/vnd.github.v3+json"
    }
    
    # Construction de l'URL
    if run_id:
        url = f"https://api.github.com/repos/{owner}/{repo}/actions/runs/{run_id}"
    elif workflow_id:
        url = f"https://api.github.com/repos/{owner}/{repo}/actions/workflows/{workflow_id}/runs"
    else:
        url = f"https://api.github.com/repos/{owner}/{repo}/actions/runs"
    
    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(url, headers=headers)
            response.raise_for_status()
            data = response.json()
            
            # Traitement des données pour le format demandé
            if run_id:
                # Cas d'une run spécifique
                jobs = [job["name"] for job in data.get("jobs", [])]
                errors = sum(1 for job in data.get("jobs", []) if job.get("conclusion") == "failure")
                return {
                    "status": data.get("status", "unknown"),
                    "errors": errors,
                    "jobs": jobs
                }
            else:
                # Cas multiple runs
                runs = data.get("workflow_runs", [])
                if runs:
                    latest_run = runs[0]
                    # Récupération des jobs depuis l'API si nécessaire
                    jobs_url = latest_run.get("jobs_url")
                    jobs = []
                    errors = 0
                    
                    if jobs_url:
                        jobs_response = await client.get(jobs_url, headers=headers)
                        jobs_response.raise_for_status()
                        jobs_data = jobs_response.json()
                        jobs = [job["name"] for job in jobs_data.get("jobs", [])]
                        errors = sum(1 for job in jobs_data.get("jobs", []) if job.get("conclusion") == "failure")
                    else:
                        jobs = [latest_run.get("name", "unnamed")]
                        errors = 1 if latest_run.get("conclusion") == "failure" else 0
                    
                    return {
                        "status": latest_run.get("conclusion", latest_run.get("status", "unknown")),
                        "errors": errors,
                        "jobs": jobs
                    }
                
                return {
                    "status": "not_found",
                    "errors": 0,
                    "jobs": []
                }
                
    except httpx.HTTPStatusError as e:
        return {
            "status": "api_error",
            "errors": 1,
            "jobs": [],
            "error_details": f"HTTP error: {e.response.status_code}"
        }
    except Exception as e:
        return {
            "status": "error",
            "errors": 1,
            "jobs": [],
            "error_details": str(e)
        }