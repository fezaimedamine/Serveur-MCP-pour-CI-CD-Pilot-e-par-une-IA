from langgraph.graph import StateGraph
from typing import List, Dict, Optional, TypedDict
import time
from openai import OpenAI
from pydantic import BaseModel
from gmail_utils import gmail_send_message
from supabase_utils import insert_confirmation_record, is_email_confirmed

client = OpenAI()
class State(TypedDict):
    email_body: str
    object_mail: str
    job_id: str
    workflow_id: str
    run_id: str
    send_email: str
    received_email: str
    steps: List[Dict[str, str]]


class gpt_responce(BaseModel):
        object_mail: Optional[str]
        email_body: Optional[str]
# Noeud 1 : Génération de mail avec GPT
class GenerateEmailNode:
    
    def __init__(self, state: State):
        self.steps = state["steps"]

    def run(self) -> Dict[str, str]:
        response = client.chat.completions.create(
            model="gpt-4",
            messages=[
                {"role": "system", "content": "Tu es un assistant pour envoyer des emails techniques. Réponds UNIQUEMENT en JSON valide, sans markdown ni texte supplémentaire."},
                {"role": "user", "content": f"Génère un objet et un corps d'email en JSON avec les clés 'object_mail' et 'email_body' à partir de ces étapes : {self.steps}"}
            ],
            temperature=0.5,
            text_format=gpt_responce,
            max_tokens=5000
        )
        msg = response.choices[0].message.content
        try:
            parsed =msg.output_parsed
            if not isinstance(parsed, gpt_responce):
                raise ValueError("La réponse n'est pas au format attendu.")
            return {
            "status": "success",
            "object_mail": parsed["object_mail"],
            "email_body": parsed["email_body"]
        }
        except Exception as e:
            return {
                "status": "error",
                "object_mail": None,
                "email_body": None,
                "error_details": str(e)
            }

        

# Noeud 2 : Envoi et enregistrement
class SendEmailNode:
    def __init__(self, state: State):
        self.state = state

    def run(self) -> Dict[str, str]:
        gmail_send_message(
            self.state["send_email"],
            self.state["received_email"],
            self.state["object_mail"],
            self.state["email_body"],
            self.state["job_id"],
            self.state["workflow_id"],
            self.state["run_id"]
        )
        insert_confirmation_record(
            self.state["received_email"],
            self.state["job_id"],
            self.state["workflow_id"],
            self.state["run_id"]
        )
        return {"status": "email_sent"}

# Noeud 3 : Attente de confirmation
def check_confirmation(state: State) -> str:
    print("Vérification de confirmation...")
    if is_email_confirmed(state["received_email"], state["job_id"]):
        print(" Confirmation reçue")
        return "confirmed"
    else:
        time.sleep(30)  # Pause entre les checks
        return "not_confirmed"

# Assemblage LangGraph
def build_graph():
    builder = StateGraph(State)
    builder.add_node("generate_email", GenerateEmailNode)
    builder.add_node("send_email", SendEmailNode)
    builder.add_node("check_confirmation", check_confirmation)

    builder.set_entry_point("generate_email")
    builder.add_edge("generate_email", "send_email")
    builder.add_edge("send_email", "check_confirmation")
    builder.add_conditional_edges("check_confirmation", {
        "confirmed": "end",
        "not_confirmed": "check_confirmation"
    })
    builder.set_finish_point("end")
    return builder.compile()
graph = build_graph()





