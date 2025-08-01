import os
import asyncio
import logging
from dotenv import load_dotenv

from langchain_mcp_adapters.client import MultiServerMCPClient
from langgraph.prebuilt import create_react_agent
from langchain_openai import ChatOpenAI  # Changement important ici

# Chargement des variables d'environnement
load_dotenv()
#"- send_steps_and_recieved_confirmation: Sends proposed fix steps to the user and waits for approval.\n"
# Logger configuration
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Configuration des variables
DEV_MODE = True

OWNER = "fezaimedamine"
REPO = "test_mcp"
WORKFLOW_ID = "153150625"
RUN_ID = "16539576469"
JOB_ID = "46778875209"
JOB_NAME = "test"
SEND_EMAIL="fezaimohamedelamine@gmail.com"
RECEIVED_EMAIL="fezaimohamedelamine@gmail.com"
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN_DEV" if DEV_MODE else "GITHUB_TOKEN_PROD")
GITHUB_TOKEN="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"
# Vérification de configuration
if not OPENAI_API_KEY:
    raise ValueError("Clé API OpenAI manquante")
if not GITHUB_TOKEN and not DEV_MODE:
    raise ValueError("Token GitHub requis en production")

async def agent_ci_cd(owner, repo, workflow_id, run_id, job_id, job_name, send_email, token , user_message, reponse=None, confirmed=False):
    # Configuration du client MCP
    client = MultiServerMCPClient({
        "ci_cd_server": {
            "command": "python",
            "args": ["-m", "server.server"],
            "transport": "stdio",
            "env": {
                "DEV_MODE": str(DEV_MODE)
            }
        }
    })

    # Récupération des outils disponibles via MCP
    tools = await client.get_tools()
    logger.info(f"Outils disponibles : {[tool.name for tool in tools]}")

    # Création du modèle LLM - CORRECTION ICI
    llm = ChatOpenAI(
        api_key=OPENAI_API_KEY,
        base_url="https://openrouter.ai/api/v1",
        model="deepseek/deepseek-chat-v3-0324:free",  # Spécifiez explicitement le modèle
        temperature=0.1
    )

    # Création de l'agent ReAct
    agent = create_react_agent(
        llm,
        tools
    )

    gh_params = {
        "owner": owner,
        "repo": repo,
        "workflow_id": workflow_id,
        "run_id": run_id,
        "job_id": job_id,
        "job_name": job_name,
        "send_email": send_email,
        "received_email": RECEIVED_EMAIL,
        "token": token,
        "user_message": user_message
    }

    # Création du prompt LLM
    if not confirmed:
        prompt_messages = [
            {
                "role": "system",
                "content": (
                    "You are a CI/CD assistant agent that helps debug and fix GitHub Actions pipeline errors using a set of intelligent tools.\n\n"
                    "Your role is to:\n"
                    "1. Carefully analyze the user's input, which may include job ,workflow , logs, or metadata.\n"
                    "2. Select the **most appropriate tool** from the list below (or reply with 'stop' if no further action is needed).\n"
                    "3. **Do not explain or summarize. Just reply with the tool name only.**\n\n"
                    "Available tools:\n"
                    "- retrigger_pipeline: Relaunches a GitHub Actions workflow.\n"
                    "- fetch_repo_metadata: Retrieves metadata about the GitHub repository.\n"
                    "- extract_errors_from_logs: Parses logs to extract and summarize error messages.\n"
                    "- get_github_job_statust: Retrieves the current status of a GitHub Actions job.\n"
                    "- generate_ci_cd_pipeline: Creates or updates a GitHub Actions pipeline configuration.\n"
                    "- smart_fix_errors_build_test: Automatically modifies the pipeline or code to fix detected issues. Corrige automatiquement l’erreur détectée. sans atendre une confirmation humaine\n"
                    "- definir_etapes_pour_corriger_erreurs: Proposes high-level steps needed to fix the identified errors.\n\n"
                    "Reply ONLY with the tool name (like 'fix_errors') or 'stop'.\n"
                    "after using the tool definir_etapes_pour_corriger_erreurs use the tool you need the confirmation of user to continue with smart_fix_errors_build_test to fix the errors .\n"
                    "and you msut use the tool retrigger_pipeline to relaunch the pipeline after tool smart_fix_errors .\n"

                )
            },
            {
                "role": "user",
                "content": f"{gh_params}"
            }
            ]
    else:
        # Si confirmé, on utilise les étapes proposées
        gh_params["user_message"] = "I confirm the steps proposed by the agent"
        prompt_messages = [
            {
                "role": "history",
                "content": reponse
            },
            {
                "role": "user",
                "content": f"{gh_params}"
            }
        ]
    try:
        agent_response = await agent.ainvoke({"messages": prompt_messages})
        logger.info(f"🧠 Réponse de l'agent : {agent_response}")
    except Exception as e:
        logger.error(f"Erreur lors de l'appel à l'agent : {e}")
    return agent_response