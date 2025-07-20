from ..shared.github_request import make_github_request
async def retrigger_pipeline(
    owner: str,
    repo: str,
    workflow_id: str = None,
    ref: str = None,
    token: str = None
):
    """
    Relance un pipeline GitHub Actions pour un dépôt donné.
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