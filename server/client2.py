import asyncio
import logging
import time
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from openai import OpenAI, APIConnectionError, RateLimitError
import os
from dotenv import load_dotenv

# Configuration initiale
load_dotenv()
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Mode développement
DEV_MODE = True
MAX_RETRIES = 3
RETRY_DELAY = 2  # seconds

class Config:
    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
    GITHUB_TOKEN = os.getenv("GITHUB_TOKEN_DEV" if DEV_MODE else "GITHUB_TOKEN_PROD")
    LLM_MODEL = "anthropic/claude-3-haiku"  # Modèle gratuit alternatif
    LLM_BASE_URL = "https://openrouter.ai/api/v1"
    
    OWNER = "fezaimohamedelamine"
    REPO = "cryptoRealtime"
    WORKFLOW_ID = "153150625"
    RUN_ID = "14178776414"
    JOB_ID = "39719871852"
    JOB_NAME = "test"

def validate_config():
    if not Config.OPENAI_API_KEY:
        raise ValueError("OpenAI API key manquante dans .env")
    
    if not Config.GITHUB_TOKEN and not DEV_MODE:
        raise ValueError("Token GitHub requis en production")

validate_config()

client_llm = OpenAI(
    api_key=Config.OPENAI_API_KEY,
    base_url=Config.LLM_BASE_URL,
    timeout=30.0
)

async def get_available_tools(session: ClientSession) -> dict:
    """Retourne les outils disponibles avec leur description"""
    tools_response = await session.list_tools()
    return {tool.name: getattr(tool, "description", "") for tool in tools_response.tools}

async def llm_decide_action(status: str, available_tools: dict, retry_count: int = 0) -> str:
    """Consulte le LLM avec gestion des rate limits"""
    tools_list = "\n".join([f"- {name}: {desc}" for name, desc in available_tools.items()])
    
    prompt = f"""
[CONTEXTE]
Vous êtes un assistant CI/CD analysant un job GitHub Actions.

[STATUT]
{status}

[OUTILS DISPONIBLES]
{tools_list}

[INSTRUCTIONS]
1. Analysez l'erreur
2. Choisissez UN outil disponible ou 'stop'
3. Répondez uniquement avec le nom de l'outil
"""

    try:
        response = client_llm.chat.completions.create(
            model=Config.LLM_MODEL,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
            max_tokens=50
        )
        decision = response.choices[0].message.content.strip().lower()
        
        if decision in available_tools:
            return decision
        return "stop"

    except RateLimitError as e:
        if retry_count < MAX_RETRIES:
            wait_time = RETRY_DELAY * (retry_count + 1)
            logger.warning(f"Rate limit atteint. Nouvelle tentative dans {wait_time}s...")
            await asyncio.sleep(wait_time)
            return await llm_decide_action(status, available_tools, retry_count + 1)
        logger.error("Rate limit persistant après plusieurs tentatives")
        return "stop"
        
    except Exception as e:
        logger.error(f"Erreur LLM: {str(e)}")
        return "stop"

async def execute_action(session: ClientSession, action: str, params: dict) -> dict:
    """Exécute une action avec gestion des erreurs"""
    try:
        if action == "get_github_job_statust":  # Correction du typo
            action = "get_github_job_status"
            
        result = await session.call_tool(action, params)
        logger.info(f"Action {action} exécutée avec succès")
        return result
    except Exception as e:
        logger.error(f"Échec de {action}: {str(e)}")
        return {"error": str(e)}

async def pilot_mcp_with_llm():
    server_params = StdioServerParameters(
        command="python",
        args=["-m", "server.server"],
        env={"DEV_MODE": str(DEV_MODE)}
    )

    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()

            # Récupération des outils
            available_tools = await get_available_tools(session)
            logger.info("Outils disponibles:\n" + "\n".join(available_tools.keys()))

            # Configuration GitHub
            gh_params = {
                "owner": Config.OWNER,
                "repo": Config.REPO,
                "workflow_id": Config.WORKFLOW_ID,
                "run_id": Config.RUN_ID,
                "job_id": Config.JOB_ID,
                "job_name": Config.JOB_NAME,
                "token": "github_test_token" if DEV_MODE else Config.GITHUB_TOKEN
            }

            if DEV_MODE:
                logger.warning("MODE DEV - Données mockées")
                status = {
                    "state": "failure",
                    "error": "SyntaxError in line 42",
                    "context": "test_file.py"
                }
            else:
                status = await execute_action(session, "get_github_job_status", gh_params)

            # Boucle principale
            for attempt in range(1, MAX_RETRIES + 1):
                logger.info(f"\n--- Tentative {attempt} ---")
                
                decision = await llm_decide_action(str(status), available_tools)
                logger.info(f"Decision: {decision}")

                if decision == "stop":
                    break

                status = await execute_action(session, decision, gh_params)
                await asyncio.sleep(1)

if __name__ == "__main__":
    try:
        asyncio.run(pilot_mcp_with_llm())
    except Exception as e:
        logger.critical(f"Erreur critique: {str(e)}")