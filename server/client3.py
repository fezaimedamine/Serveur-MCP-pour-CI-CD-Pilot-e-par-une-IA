import asyncio
import logging
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from openai import OpenAI
import os
from dotenv import load_dotenv
from typing import List, Dict, Any

# Configuration initiale
load_dotenv()
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Mode développement
DEV_MODE = True  # Mettre à False en production

class Config:
    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
    GITHUB_TOKEN = os.getenv("GITHUB_TOKEN_DEV" if DEV_MODE else "GITHUB_TOKEN_PROD")
    LLM_MODEL = "deepseek/deepseek-chat-v3-0324:free"
    LLM_BASE_URL = "https://openrouter.ai/api/v1"
    
    # Paramètres GitHub
    OWNER = "fezaimohamedelamine"
    REPO = "cryptoRealtime"
    WORKFLOW_ID = "153150625"
    RUN_ID = "14178776414"
    JOB_ID = "39719871852"
    JOB_NAME = "test"

def validate_config():
    """Valide la configuration requise"""
    if not Config.OPENAI_API_KEY:
        raise ValueError("OpenAI API key manquante dans .env")
    
    if not Config.GITHUB_TOKEN and not DEV_MODE:
        raise ValueError("Token GitHub requis en production")

validate_config()

# Client OpenAI
client_llm = OpenAI(
    api_key=Config.OPENAI_API_KEY,
    base_url=Config.LLM_BASE_URL
)

async def get_available_tools(session: ClientSession) -> List[str]:
    """Récupère la liste des outils disponibles"""
    tools_response = await session.list_tools()
    return [tool.name for tool in tools_response.tools]

def parse_llm_response(response: str, available_tools: List[str]) -> str:
    """Nettoie et valide la réponse du LLM"""
    response = response.strip().lower()
    
    # Extraction si format structuré
    if "Action:" in response:
        response = response.split("Action:")[-1].strip()
    
    if response in available_tools:
        return response
    
    logger.warning(f"Réponse LLM non valide: {response} (outils valides: {available_tools})")
    return "stop"

async def llm_decide_action(status: str, available_tools: List[str]) -> str:
    """Consulte le LLM pour décider de l'action à prendre"""
    tools_list = "\n".join([f"- {tool}" for tool in available_tools])
    
    prompt = f"""
[SYSTÈME]
Vous êtes un assistant CI/CD expert dans GitHub Actions.
Analysez l'état du job et recommandez UNE action parmi celles disponibles.

[STATUT DU JOB]
{status}

[OUTILS DISPONIBLES]
{tools_list}

[FORMAT DE RÉPONSE]
Analyse: <analyse courte>
Action: <nom_outil_ou_stop>
"""

    try:
        response = client_llm.chat.completions.create(
            model=Config.LLM_MODEL,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
            timeout=15
        )
        full_response = response.choices[0].message.content
        logger.debug(f"Réponse complète LLM:\n{full_response}")
        return parse_llm_response(full_response, available_tools)
    except Exception as e:
        logger.error(f"Erreur LLM: {str(e)}")
        return "stop"

async def get_job_status(session: ClientSession, params: Dict[str, Any]) -> Dict[str, Any]:
    """Récupère le statut du job GitHub"""
    try:
        return await session.call_tool("get_github_job_status", params)
    except Exception as e:
        logger.error(f"Erreur récupération statut: {str(e)}")
        return {"error": str(e)}

async def execute_action(
    session: ClientSession,
    action: str,
    params: Dict[str, Any],
    available_tools: List[str]
) -> Dict[str, Any]:
    """Exécute une action avec gestion des erreurs"""
    if action not in available_tools:
        logger.error(f"Tentative d'exécuter un outil indisponible: {action}")
        return {"error": f"Outil {action} non disponible"}
    
    try:
        result = await session.call_tool(action, params)
        logger.info(f"Action {action} exécutée avec succès")
        return result
    except Exception as e:
        logger.error(f"Échec exécution {action}: {str(e)}")
        return {"error": str(e)}

async def pilot_mcp_with_llm():
    """Point d'entrée principal du pilote MCP"""
    server_params = StdioServerParameters(
        command="python",
        args=["-m", "server.server"],
        env={"DEV_MODE": str(DEV_MODE)}
    )

    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()

            # Récupération des outils disponibles
            available_tools = await get_available_tools(session)
            logger.info(f"Outils MCP disponibles: {available_tools}")

            # Configuration des paramètres GitHub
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
                logger.warning("MODE DÉVELOPPEMENT ACTIF - Utilisation de données mock")
                status = {
                    "state": "failure",
                    "errors": ["SyntaxError in test_file.py"],
                    "mock_data": True
                }
            else:
                status = await get_job_status(session, gh_params)

            # Boucle de décision
            max_attempts = 3
            for attempt in range(1, max_attempts + 1):
                logger.info(f"\n=== Tentative {attempt}/{max_attempts} ===")
                
                decision = await llm_decide_action(str(status), available_tools)
                logger.info(f"Action choisie: {decision}")

                if decision == "stop":
                    logger.info("Arrêt recommandé par le LLM")
                    break

                status = await execute_action(session, decision, gh_params, available_tools)
                
                # Petite pause entre les actions
                await asyncio.sleep(1)

if __name__ == "__main__":
    try:
        asyncio.run(pilot_mcp_with_llm())
    except KeyboardInterrupt:
        logger.info("Arrêt manuel par l'utilisateur")
    except Exception as e:
        logger.critical(f"Erreur critique: {str(e)}", exc_info=True)