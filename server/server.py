from dotenv import load_dotenv
from openai import OpenAI
from mcp.server.fastmcp import FastMCP
import os

# Charger variables
load_dotenv()
api_key = os.getenv("OPENAI_API_KEY")
if not api_key:
    raise ValueError("OPENAI_API_KEY environment variable not set")

client = OpenAI(api_key=api_key)
mcp = FastMCP("ci_cd", host="localhost", port=8000)

# Importer les outils (sans décorateurs)
from .tools.get_github_job_status import get_github_job_statust
from .tools.get_logs_and_context import get_logs_and_contextt
from .tools.send_steps_and_recieved_confirmation import send_steps_and_recieved_confirmation
from .tools.fix_errors import smart_fix_errors_build_test
from .tools.definir_etapes_pour_corriger_erreurs import definir_etapes_pour_corriger_erreurs

# Ajouter les outils avec le décorateur ici
mcp.add_tool(mcp.tool()(get_github_job_statust))
mcp.add_tool(mcp.tool()(get_logs_and_contextt))
mcp.add_tool(mcp.tool()(definir_etapes_pour_corriger_erreurs))
mcp.add_tool(mcp.tool()(send_steps_and_recieved_confirmation))
mcp.add_tool(mcp.tool()(smart_fix_errors_build_test))

if __name__ == "__main__":
    mcp.run()
