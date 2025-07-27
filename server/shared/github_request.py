import httpx
from mcp.server.fastmcp import FastMCP
import zipfile, io, re, os
import base64
import asyncio
from typing import Dict, List, Optional

from email.message import EmailMessage

import google.auth
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

# Configuration
MAX_FILE_SIZE = 1024 * 1024  # 1MB
API_TIMEOUT = 30.0
MAX_RETRIES = 3
RETRY_DELAY = 2

ERROR_PATTERNS = {
    'python': r'File "(.*?)", line (\d+)',
    'javascript': r'at (.*?):(\d+):(\d+)',
    'typescript': r'(?:at (.*?):(\d+):(\d+)|error TS\d+: (.*?) \((\d+),(\d+)\)|.*?\.ts\((\d+),(\d+)\):)',
    'java': r'at (.*?)\((.*?):(\d+)\)',
    'golang': r'(.*?):(\d+):(\d+):',
    'rust': r'error.*?--> (.*?):(\d+):(\d+)',
    'generic': r'(error|Error|ERROR).*?in (.*?) at line (\d+)'
}

async def make_github_request(method: str, url: str, headers: dict, **kwargs) -> httpx.Response:
    async with httpx.AsyncClient(timeout=API_TIMEOUT) as client:
        for attempt in range(MAX_RETRIES):
            try:
                response = await client.request(method, url, headers=headers, follow_redirects=True, **kwargs)
                response.raise_for_status()
                return response
            except httpx.TimeoutException:
                if attempt == MAX_RETRIES - 1:
                    raise
                await asyncio.sleep(RETRY_DELAY ** attempt)
            except httpx.HTTPStatusError as e:
                if e.response.status_code == 429:
                    if attempt == MAX_RETRIES - 1:
                        raise
                    await asyncio.sleep(RETRY_DELAY ** (attempt + 1))
                else:
                    raise
