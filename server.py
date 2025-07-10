import httpx
from mcp.server.fastmcp import FastMCP
import zipfile, io, re, os

mcp = FastMCP("ci_cd")

@mcp.tool()
async def get_github_pipeline_status(
    owner: str,
    repo: str,
    workflow_id: str = None,
    run_id: str = None,
    token: str = None
) -> dict:
    """
    Fetches the status of a GitHub pipeline (workflow run) and returns detailed job info.

    Args:
        owner: Repository owner (organization or username)
        repo: Repository name
        workflow_id: Workflow ID (optional)
        run_id: Specific run ID (optional)
        token: GitHub personal access token

    Returns:
        dict: Detailed run info and list of jobs with their status/conclusion
    """
    headers = {
        "Authorization": f"token {token}",
        "Accept": "application/vnd.github.v3+json"
    }

    if run_id and not workflow_id:
        url = f"https://api.github.com/repos/{owner}/{repo}/actions/runs/{run_id}"
    elif workflow_id and not run_id:
        url = f"https://api.github.com/repos/{owner}/{repo}/actions/workflows/{workflow_id}/runs"
    else:
        url = f"https://api.github.com/repos/{owner}/{repo}/actions/runs"

    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(url, headers=headers)
            response.raise_for_status()
            data = await response.json()

            # Cas: run_id donné
            if run_id and not workflow_id:
                jobs_url = data.get("jobs_url")
                job_details = []
                if jobs_url:
                    jobs_response = await client.get(jobs_url, headers=headers)
                    jobs_response.raise_for_status()
                    jobs_data = await jobs_response.json()

                    for job in jobs_data.get("jobs", []):
                        job_details.append({
                            "job_id": job.get("id"),
                            "name": job.get("name"),
                            "status": job.get("status"),
                            "conclusion": job.get("conclusion")
                        })

                return {
                    "run_id": run_id,
                    "run_url": data.get("html_url"),
                    "status": data.get("status"),
                    "conclusion": data.get("conclusion"),
                    "jobs": job_details
                }

            # Cas: workflow_id donné ou rien → on prend la dernière exécution
            else:
                runs = data.get("workflow_runs", [])
                if not runs:
                    return {
                        "status": "not_found",
                        "conclusion": None,
                        "run_id": None,
                        "run_url": None,
                        "jobs": []
                    }

                latest_run = runs[0]
                run_id = latest_run.get("id")
                run_url = latest_run.get("html_url")
                jobs_url = latest_run.get("jobs_url")

                job_details = []
                if jobs_url:
                    jobs_response = await client.get(jobs_url, headers=headers)
                    jobs_response.raise_for_status()
                    jobs_data = await jobs_response.json()

                    for job in jobs_data.get("jobs", []):
                        job_details.append({
                            "job_id": job.get("id"),
                            "name": job.get("name"),
                            "status": job.get("status"),
                            "conclusion": job.get("conclusion")
                        })

                return {
                    "run_id": run_id,
                    "run_url": run_url,
                    "status": latest_run.get("status"),
                    "conclusion": latest_run.get("conclusion"),
                    "jobs": job_details
                }

    except httpx.HTTPStatusError as e:
        return {
            "status": "api_error",
            "conclusion": None,
            "run_id": run_id,
            "run_url": url,
            "jobs": [],
            "error_details": f"HTTP error: {e.response.status_code}"
        }

    except Exception as e:
        return {
            "status": "error",
            "conclusion": None,
            "run_id": run_id,
            "run_url": url,
            "jobs": [],
            "error_details": str(e)
        }

@mcp.tool()
async def get_logs_and_context(repo:str , owner:str ,  run_id:str, jobs:list , status:str, errors:int , token: str = None) -> dict:
    headers = {"Authorization": f"token {token}"}
    result = {}
    for job in jobs:
        logs_url = f"https://api.github.com/repos/{owner}/{repo}/actions/jobs/{job["job_id"]}/logs"
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(logs_url, headers=headers)
                response.raise_for_status()
                zip_data = zipfile.ZipFile(io.BytesIO(response.content))
                for name in zip_data.namelist():
                    if name.endswith(".txt"):
                        job_name = name.replace(".txt", "")
                        content = zip_data.read(name).decode("utf-8", errors="ignore")
                        result[job_name] = {
                            "raw": content,
                            "errors": []
                        }
                        # Détection simple d’erreurs
                        for match in re.finditer(r'File "(.*?)", line (\d+)', content):
                            file_path = match.group(1)
                            line_num = int(match.group(2))
                            error_line = get_error_line_around(content, match.end())

                            try:
                                with open(file_path, "r", encoding="utf-8") as f:
                                    code_lines = f.readlines()
                                    start = max(0, line_num - 3)
                                    end = min(len(code_lines), line_num + 2)
                                    context = [line.strip() for line in code_lines[start:end]]
                            except FileNotFoundError:
                                context = []
                            result[job_name]["errors"].append({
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
    Retourne la ligne d'erreur suivante après un 'File "...", line ...'
    """
    lines = text[start_index:].splitlines()
    for line in lines:
        if line.strip() and not line.startswith(" "):
            return line.strip()
    return "unknown"
