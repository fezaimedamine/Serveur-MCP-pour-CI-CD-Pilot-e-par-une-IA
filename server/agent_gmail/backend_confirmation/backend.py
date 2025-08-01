from fast_api import FastAPI, HTTPException
from pydantic import BaseModel
from ..supabase_utils import insert_confirmation_record
app = FastAPI()
@app.post("/confirm-email/")
def confirm_email(email: str,
    job_id: str,
    workflow_id: str,
    run_id: str):
    try:
        insert_confirmation_record(
            email,
            job_id,
            workflow_id,
            run_id,
            is_confirmed=True
        )
        return {"status": "confirmation_saved"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
