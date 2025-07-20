from dotenv import load_dotenv
from supabase import create_client, Client
import os

load_dotenv()
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")
supabase: Client = create_client("https://supabase.com/dashboard/project/sffklbwzlfvewhjbxael", SUPABASE_KEY)

def insert_confirmation_record(email, job_id, workflow_id, run_id, is_confirmed=False):
    return supabase.table("email_confirmations").insert({
        "email": email,
        "job_id": job_id,
        "workflow_id": workflow_id,
        "run_id": run_id,
        "is_confirmed": is_confirmed,
        "created_at": "now()"
    }).execute()

def is_email_confirmed(email, job_id):
    result = supabase.table("email_confirmations") \
        .select("is_confirmed") \
        .eq("email", email) \
        .eq("job_id", job_id) \
        .execute()
    return result.data and result.data[0]["is_confirmed"]
