import httpx
from mcp.server.fastmcp import FastMCP
import zipfile, io, re, os
import base64

mcp = FastMCP("ci_cd")

@mcp.tool()
async def get_github_job_status(
    owner: str,
    repo: str,
    workflow_id: str = None,
    run_id: str = None,
    job_id: str=None,
    token: str = None
) -> dict:
    """
    Fetches the status of a job of  pipeline (workflow run job) and returns detailed job info.

    Args:
        owner: Repository owner (organization or username)
        repo: Repository name
        workflow_id: Workflow ID (optional)
        run_id: Specific run ID (optional)
        job_id: Specific job ID 
        token: GitHub personal access token

    Returns:
        dict: Detailed job info
    """
    headers = {
        "Authorization": f"token {token}",
        "Accept": "application/vnd.github.v3+json"
    }

    if job_id:
        url = f"https://api.github.com/repos/{owner}/{repo}/actions/jobs/{job_id}"
    else:
        url=None
        return {"add_info":"you must give the job ID to extract the status"}
    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(url, headers=headers)
            response.raise_for_status()
            job_data = await response.json()
            job_details ={
                        "job_id": job_data.get("id"),
                        "name": job_data.get("name"),
                        "status": job_data.get("status"),
                        "run_id":run_id,
                        "workflow_id":workflow_id,
                        "conclusion": job_data.get("conclusion")}
            return job_details
    except httpx.HTTPStatusError as e:
        return {
            "job_id":job_id,
            "status": "api_error",
            "conclusion": None,
            "workflow_id":workflow_id,
            "run_id": run_id,
            "error_details": f"HTTP error: {e.response.status_code}"
        }

    except Exception as e:
        return {
            "job_id":job_id,
            "status": "error",
            "conclusion": None,
            "run_id": run_id,
            "workflow":workflow_id,
            "error_details": str(e)
        }

@mcp.tool()
async def get_logs_and_context(
    repo: str,
    owner: str,
    run_id: str,
    job_id: str,
    workflow_id: str,
    status: str,
    token: str = None,
    ref: str = "main"  # ou "master", ou sha du commit
) -> dict:
    """
    Récupère les logs d’un job spécifique et extrait les erreurs
    avec leur contexte de code depuis GitHub (pas local).
    """
    headers = {
        "Authorization": f"token {token}",
        "Accept": "application/vnd.github.v3+json"
    }
    logs_url = f"https://api.github.com/repos/{owner}/{repo}/actions/jobs/{job_id}/logs"
    result = {}

    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(logs_url, headers=headers)
            response.raise_for_status()
            content = response.text
            result["raw"] = content
            result["errors"] = []

            # Recherche d'erreurs dans les logs
            for match in re.finditer(r'File "(.*?)", line (\d+)', content):
                file_path = match.group(1)
                line_num = int(match.group(2))
                error_line = get_error_line_around(content, match.end())

                # Appel à l’API GitHub pour récupérer le contenu du fichier
                file_url = f"https://api.github.com/repos/{owner}/{repo}/contents/{file_path}?ref={ref}"
                try:
                    file_response = await client.get(file_url, headers=headers)
                    file_response.raise_for_status()
                    file_data = file_response.json()

                    # Contenu encodé en base64
                    if file_data.get("encoding") == "base64":
                        decoded = base64.b64decode(file_data["content"]).decode("utf-8", errors="ignore")
                        code_lines = decoded.splitlines()
                        start = max(0, line_num - 3)
                        end = min(len(code_lines), line_num + 2)
                        context = code_lines[start:end]
                    else:
                        context = []

                except Exception as fetch_err:
                    context = []

                result["errors"].append({
                    "file": file_path,
                    "line": line_num,
                    "message": error_line,
                    "code_context": context
                })

    except Exception as e:
        return {"logs": None, "error": str(e)}

    return {"logs": result}


def get_error_line_around(text: str, start_index: int) -> str:
    """
    Retourne la ligne suivante après une erreur détectée ("File ... line ...")
    """
    lines = text[start_index:].splitlines()
    for line in lines:
        if line.strip() and not line.startswith(" "):
            return line.strip()
    return "unknown"