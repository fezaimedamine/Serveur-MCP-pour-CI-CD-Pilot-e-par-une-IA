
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
from ..shared.github_request import make_github_request
from openai import OpenAI
from ..main import client
from ..main import mcp

# Configuration
MAX_FILE_SIZE = 1024 * 1024  # 1MB
API_TIMEOUT = 30.0
MAX_RETRIES = 3
RETRY_DELAY = 2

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
