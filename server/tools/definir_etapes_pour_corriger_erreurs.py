from typing import Dict, List, Optional
from ..shared.llm_client import client

# Configuration
MAX_FILE_SIZE = 1024 * 1024  # 1MB
API_TIMEOUT = 30.0
MAX_RETRIES = 3
RETRY_DELAY = 2
def definir_etapes_pour_corriger_erreurs(
    errors: List[Dict[str, str]],
) -> List[Dict[str, str]]:
    """
    Determines the steps required to fix errors detected in a job's logs.

    Args:
        errors (List[Dict[str, str]]): A list of detected errors, where each error is a dictionary containing:
                                       - error_description (str): a final error description based on the output 
                                         from the 'get_logs_and_context' tool.

    Returns:
        List[Dict[str, str]]: A list of dictionaries where each contains:
            - error_num (int): The error number (1-based index).
            - steps (str): Recommended steps to fix the corresponding error.
    """
    if not errors:
        return [{"error_num": 0, "steps": "Aucune erreur détectée."}]

    steps = []

    for i, error in enumerate(errors, start=1):
        error_description = error.get("error_description", "Erreur non spécifiée")

        try:
            response = client.chat.completions.create(
                model="deepseek/deepseek-chat-v3-0324:free",  # ou GPT-4 si tu utilises OpenAI directement
                messages=[
                    {"role": "system", "content": "You are a helpful assistant for providing steps to fix errors."},
                    {"role": "user", "content": f"Given the error: {error_description}, provide steps to fix it."}
                ],
                max_tokens=1000,
                temperature=0.5
            )

            steps.append({
                "error_num": i,
                "steps": response.choices[0].message.content.strip()
            })

        except Exception as e:
            steps.append({
                "error_num": i,
                "steps": f"Erreur lors de la génération des étapes: {str(e)}"
            })

    return steps
