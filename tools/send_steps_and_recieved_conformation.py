import httpx
from mcp.server.fastmcp import FastMCP
import zipfile, io, re, os
import base64
import asyncio
from typing import Dict, List, Optional
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from ..shared.github_request import make_github_request
from ..agent_gmail.agent_email import graph
from ..main import client
from ..main import mcp

# Configuration
MAX_FILE_SIZE = 1024 * 1024  # 1MB
API_TIMEOUT = 30.0
MAX_RETRIES = 3
RETRY_DELAY = 2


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

    