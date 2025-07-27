from langgraph.graph import StateGraph
from typing import List, Dict, Optional, TypedDict
from pydantic import BaseModel
from openai import OpenAI
import json, time, asyncio
from .gmail_utils import gmail_send_message
from .supabase_utils import insert_confirmation_record, is_email_confirmed
from langgraph.graph import StateGraph, START, END

from openai import OpenAI
from dotenv import load_dotenv
import os
load_dotenv()
api_key = os.getenv("OPENAI_API_KEY")
if not api_key:
    raise ValueError("OPENAI_API_KEY environment variable not set")
client = OpenAI(api_key=api_key,base_url="https://openrouter.ai/api/v1")

# État global partagé entre les noeuds
class State(TypedDict, total=False):
    email_body: Optional[str]
    object_mail: Optional[str]
    job_id: str
    workflow_id: str
    run_id: str
    send_email: str
    received_email: str
    steps: List[Dict[str, str]]
    status: Optional[str]
    error_details: Optional[str]
    timestamp: Optional[float]

# Réponse attendue du modèle GPT
class gpt_response(BaseModel):
    object_mail: Optional[str]
    email_body: Optional[str]

# Noeud 1 : Génération d'email
class GenerateEmailNode:
    def run(self, state: State) -> State:
        try:
            response = client.chat.completions.create(
                model="deepseek/deepseek-chat-v3-0324:free",
                messages=[
                    {"role": "system", "content": "Tu es un assistant pour envoyer des emails techniques. Réponds UNIQUEMENT en JSON valide, sans markdown."},
                    {"role": "user", "content": f"Génère un objet et un corps d'email en JSON avec les clés 'object_mail' et 'email_body' à partir de ces étapes : {state['steps']}"}
                ],
                temperature=0.5,
                max_tokens=500
            )

            msg = response.choices[0].message.content
            parsed = json.loads(msg)  # on parse le JSON

            return {
                **state,
                "object_mail": parsed.get("object_mail"),
                "email_body": parsed.get("email_body"),
                "status": "email_generated"
            }

        except Exception as e:
            return {
                **state,
                "status": "error",
                "error_details": f"Erreur GPT : {str(e)}"
            }

# Noeud 2 : Envoi d'email et enregistrement
class SendEmailNode:
    def run(self, state: State) -> State:
        try:
            gmail_send_message(
                state["send_email"],
                state["received_email"],
                state["object_mail"],
                state["email_body"],
                state["job_id"],
                state["workflow_id"],
                state["run_id"]
            )

            insert_confirmation_record(
                state["received_email"],
                state["job_id"],
                state["workflow_id"],
                state["run_id"]
            )

            return {
                **state,
                "status": "email_sent",
                "timestamp": time.time()
            }

        except Exception as e:
            return {
                **state,
                "status": "error",
                "error_details": f"Erreur envoi : {str(e)}"
            }

# Noeud 3 : Vérification de confirmation
async def check_confirmation(state: State) -> str:
    for _ in range(10):
        if is_email_confirmed(state["received_email"], state["job_id"]):
            return "confirmed"
        await asyncio.sleep(10)
    return "not_confirmed"

# Construction du graphe
def build_graph():
    builder = StateGraph(State)
    
    builder.add_node("generate_email", GenerateEmailNode)
    builder.add_node("send_email", SendEmailNode)
    builder.add_node("check_confirmation", check_confirmation)

    builder.set_entry_point("generate_email")
    builder.add_edge("generate_email", "send_email")
    builder.add_edge("send_email", "check_confirmation")
    
    builder.add_conditional_edges(
    "check_confirmation",
    lambda state, _: state["status"],
    {
        "confirmed": END,
        "not_confirmed": "check_confirmation"
    }
)
    return builder.compile()

graph = build_graph()

