from typing import Dict, List, Optional, TypedDict
from pydantic import BaseModel
from ..main import client, mcp
from ..shared.github_request import make_github_request
import base64

class FixErrorsResponse:
    error: str

class each_task(TypedDict):
    line_number: int
    correction_type: str
    correction: str

class Fix_file(FixErrorsResponse, TypedDict):
    file_path: str
    tasks: List[each_task]

class create_missing_files(FixErrorsResponse, TypedDict):
    file_path: str
    content: str

class FixErrorsBuild(TypedDict):
    error: Dict[str, FixErrorsResponse]


# Fonction utilitaire pour récupérer le SHA d'un fichier
def get_file_sha(owner, repo, path, ref, headers):
    url = f"https://api.github.com/repos/{owner}/{repo}/contents/{path}?ref={ref}"
    response = make_github_request("GET", url, headers=headers)
    if response.status_code == 200:
        return response.json().get("sha")
    return None


@mcp.tool()
def fix_errors_build(
    correction: str,
    confirmation: bool = False,
    job_id: Optional[str] = None,
    run_id: Optional[str] = None,
    workflow_id: Optional[str] = None,
    owner: Optional[str] = None,
    repo: Optional[str] = None,
    ref: Optional[str] = "main",
    token: Optional[str] = None,
) -> Dict[str, str]:
    """
    Applique les corrections aux erreurs détectées dans les logs CI/CD (build, test, etc.).

    Args:
        correction (str): Contenu ou patch à appliquer sous forme json :{ }.
        confirmation (bool): Si vrai, applique la correction.
        job_id, run_id, workflow_id: Identifiants du job.
        owner, repo, ref: Infos sur le dépôt GitHub.
        token (str): Token d'authentification GitHub.

    Returns:
        dict: Résultat de l'opération.
    """
    if not token:
        return {"error": "GitHub token is required", "status": "invalid_token"}

    if not owner or not repo:
        return {"error": "Owner and repo are required", "status": "missing_parameters"}

    if not job_id or not run_id or not workflow_id:
        return {"error": "Job ID, Run ID, and Workflow ID are required", "status": "missing_parameters"}

    if not confirmation:
        return {
            "job_id": job_id,
            "run_id": run_id,
            "workflow_id": workflow_id,
            "owner": owner,
            "repo": repo,
            "ref": ref,
            "status": "pending",
            "message": "Correction en attente de confirmation"
        }

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github.v3+json"
    }

    try:
        # Exemple : correction = '{"file_path": "src/app/example.py", "content": "print(\\"Hello Fix\\")"}'
        import json
        data = json.loads(correction)
        file_path = data["file_path"]
        new_content = data["content"]

        # Encode en base64 pour GitHub
        encoded_content = base64.b64encode(new_content.encode("utf-8")).decode("utf-8")

        sha = get_file_sha(owner, repo, file_path, ref, headers)

        # Préparation de la requête PUT pour modifier le fichier
        payload = {
            "message": f"fix: apply correction from job {job_id}",
            "content": encoded_content,
            "branch": ref,
        }
        if sha:
            payload["sha"] = sha

        url = f"https://api.github.com/repos/{owner}/{repo}/contents/{file_path}"
        response = make_github_request("PUT", url, headers=headers, json=payload)

        if response.status_code in [200, 201]:
            return {
                "job_id": job_id,
                "run_id": run_id,
                "workflow_id": workflow_id,
                "owner": owner,
                "repo": repo,
                "ref": ref,
                "file_path": file_path,
                "status": "success",
                "message": "Correction applied successfully"
            }
        else:
            return {
                "status": "failed",
                "error": response.json().get("message", "Unknown error"),
                "details": response.text
            }

    except Exception as e:
        return {
            "status": "error",
            "error_details": str(e)
        }
