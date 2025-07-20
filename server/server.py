from openai import OpenAI
from mcp.server.fastmcp import FastMCP
import os
api_key = os.getenv("OPENAI_API_KEY")

if not api_key:
    raise ValueError("OPENAI_API_KEY environment variable not set")
client = OpenAI(api_key= api_key)
mcp = FastMCP("ci_cd")
from tools import get_github_job_status, get_logs_and_context, send_steps_and_recieved_confirmation, fix_errors
mcp.add_tool(get_github_job_status)
mcp.add_tool(get_logs_and_context)
mcp.add_tool(send_steps_and_recieved_confirmation)
mcp.add_tool(fix_errors)
if __name__ == "__main__":
    mcp.run(host="localhost", port=8000)
