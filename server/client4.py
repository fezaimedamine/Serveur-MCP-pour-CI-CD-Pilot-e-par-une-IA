import os
import asyncio
import logging
from dotenv import load_dotenv

from langchain_mcp_adapters.client import MultiServerMCPClient
from langgraph.prebuilt import create_react_agent
from langchain_openai import ChatOpenAI  # Changement important ici

# Chargement des variables d'environnement
load_dotenv()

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

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN_DEV" if DEV_MODE else "GITHUB_TOKEN_PROD")
GITHUB_TOKEN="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"
# Vérification de configuration
if not OPENAI_API_KEY:
    raise ValueError("Clé API OpenAI manquante")
if not GITHUB_TOKEN and not DEV_MODE:
    raise ValueError("Token GitHub requis en production")

async def main():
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
    # Données factices pour test ou récupérer dynamiquement via MCP
    job_status = {
        "state": "failure",
        "errors": ["ModuleNotFoundError: No module named 'requests'"],
        "mock_data": True
    }

    gh_params = {
        "owner": OWNER,
        "repo": REPO,
        "workflow_id": WORKFLOW_ID,
        "run_id": RUN_ID,
        "job_id": JOB_ID,
        "job_name": JOB_NAME,
        "token": GITHUB_TOKEN if DEV_MODE else GITHUB_TOKEN
    }

    # Création du prompt LLM
    prompt_messages = [
        {
            "role": "system",
            "content": (
                "Vous êtes un assistant CI/CD pour corriger des erreurs sur GitHub Actions.\n"
                "1. Analysez les erreurs ci-dessous.\n"
                "2. Choisissez UN outil disponible ou 'stop'.\n"
                "3. Répondez uniquement avec le nom de l'outil sans explication."
            )
        },
        {
            "role": "user",
            "content": f"{gh_params}"
        }
    ]

    # Lancement de l'agent
    try:
        agent_response = await agent.ainvoke({"messages": prompt_messages})
        logger.info(f"🧠 Réponse de l'agent : {agent_response}")
    except Exception as e:
        logger.error(f"Erreur lors de l'appel à l'agent : {e}")

if __name__ == "__main__":
    asyncio.run(main())