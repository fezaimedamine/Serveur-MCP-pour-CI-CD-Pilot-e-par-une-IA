import asyncio
from server.shared.github_request import make_github_request

print("start request: ")

headers = {
    "Authorization": f"Bearer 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",
    "Accept": "application/vnd.github.v3+json"
}

async def main():
    try:
        response = await make_github_request(
            "GET",
            "https://api.github.com/repos/fezaimedamine/test_mcp/actions/jobs/46778875209/logs",
            headers
        )
        print("Status:", response.status_code)
        print("Final URL:", response.url)
        print("Body:", response.text)
    except Exception as e:
        print("Erreur :", e)

# Lance le code async
asyncio.run(main())
