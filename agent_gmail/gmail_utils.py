from email.message import EmailMessage
import google.auth
from googleapiclient.discovery import build
import base64

def gmail_send_message(send_email, received_email, object_mail, body, job_id, workflow_id, run_id):
    creds, _ = google.auth.default()
    service = build("gmail", "v1", credentials=creds)

    confirm_link = f"https://ton-backend.com/confirm?email={received_email}&job_id={job_id}&workflow_id={workflow_id}&run_id={run_id}"
    body += f"\n\n➡️ Veuillez confirmer la réception en cliquant ici : {confirm_link}"

    message = EmailMessage()
    message.set_content(body)
    message["To"] = received_email
    message["From"] = send_email
    message["Subject"] = object_mail

    encoded_message = base64.urlsafe_b64encode(message.as_bytes()).decode()
    send_message = (
        service.users()
        .messages()
        .send(userId="me", body={"raw": encoded_message})
        .execute()
    )
    return send_message
