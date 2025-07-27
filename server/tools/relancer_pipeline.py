from ..shared.github_request import make_github_request
async def retrigger_pipeline(
    owner: str,
    repo: str,
    workflow_id: str = None,
    ref: str = None,
    token: str = None
):
    """
    Asynchronously retriggers a GitHub Actions workflow for a given repository.

    This function is useful for restarting a pipeline (workflow) after changes have been made 
    to the code or workflow configuration. It dispatches a GitHub Actions workflow run 
    using the GitHub REST API.

    Args:
        owner (str): The owner (username or organization) of the GitHub repository.
        repo (str): The name of the repository.
        workflow_id (str, optional): The ID or filename of the workflow to be triggered (e.g., 'ci.yml').
        ref (str, optional): The Git reference (e.g., branch name like 'main' or 'develop') to run the workflow on.
        token (str, optional): A GitHub personal access token (PAT) with appropriate permissions 
            to authorize the request (usually with `workflow` scope).

    Returns:
        dict: A dictionary containing the result of the operation:
            - On success: message, status, workflow_id, ref, and response content.
            - On failure: error message, status, workflow_id, ref, and response content.
    """

    url = f"https://api.github.com/repos/{owner}/{repo}/actions/workflows/{workflow_id}/dispatches"
    
    if not token:
        return {"error": "Erreur: token."}

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github.v3+json"
    }
    payload = {
        "ref": ref,
        "inputs": {
            "retriggered": "true"
        }
    }
    response = await make_github_request("POST", url, headers, json=payload)

    if response.status_code == 201 or response.status_code == 200:
        
        return {
            "message": "Pipeline relancé avec succès",
            "status": "success",
            "workflow_id": workflow_id,
            "ref": ref,
            "Réponse:": response.json()
        }
    else:
        return {
            "error": "Erreur lors de la relance du pipeline",
            "status": "error",
            "workflow_id": workflow_id,
            "ref": ref,
            "Réponse:": response.json()
        }