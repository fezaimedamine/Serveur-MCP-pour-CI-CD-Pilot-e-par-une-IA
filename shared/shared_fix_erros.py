import asyncio
import base64
import json
from typing import Dict, List, Optional, TypedDict, Union
from ..main import client, mcp
from ..shared.github_request import make_github_request
class FileOperation(TypedDict):
    error_type: str  # "modify", "delete", "add"
    file_path: str
    line_number: Optional[int]
    code_to_modify: Optional[str]
    new_code: Optional[str]
    position: Optional[str]  # "before", "after", "replace" for add


class NewFileOperation(TypedDict):
    error_type: str  # "new_file"
    file_path: str
    content: str


def encode_content(content: str) -> str:
    """Encodes a string in base64"""
    return base64.b64encode(content.encode("utf-8")).decode("utf-8")


async def get_file_content(owner: str, repo: str, path: str, ref: str, headers: dict) -> Optional[str]:
    url = f"https://api.github.com/repos/{owner}/{repo}/contents/{path}?ref={ref}"
    response = await make_github_request("GET", url, headers=headers)

    if response.status_code == 200:
        file_data = response.json()
        if file_data.get("type") == "file":
            content = base64.b64decode(file_data["content"]).decode("utf-8")
            return content, file_data.get("sha")
    return None, None


def apply_file_modifications(content: str, operations: List[FileOperation]) -> str:
    """Modifies the content of a file based on a list of operations"""
    lines = content.splitlines()

    # Process from bottom to top to prevent line shifting issues
    sorted_ops = sorted(operations, key=lambda x: x.get("line_number", 0) or 0, reverse=True)

    for op in sorted_ops:
        error_type = op["error_type"]
        line_num = op.get("line_number", 0)

        if error_type == "delete":
            if 1 <= line_num <= len(lines):
                lines.pop(line_num - 1)

        elif error_type == "modify":
            if 1 <= line_num <= len(lines):
                if op.get("code_to_modify") and op.get("new_code"):
                    lines[line_num - 1] = lines[line_num - 1].replace(op["code_to_modify"], op["new_code"])
                elif op.get("new_code"):
                    lines[line_num - 1] = op["new_code"]

        elif error_type == "add":
            new_code = op.get("new_code", "")
            position = op.get("position", "after")

            if line_num == 0:
                lines.insert(0, new_code)
            elif line_num > len(lines):
                lines.append(new_code)
            else:
                if position == "before":
                    lines.insert(line_num - 1, new_code)
                elif position == "after":
                    lines.insert(line_num, new_code)
                elif position == "replace":
                    lines[line_num - 1] = new_code

    return "\n".join(lines)


async def generate_new_files(new_files: List[NewFileOperation], owner: str, repo: str, ref: str, headers: dict, job_id: str, results: List[Dict[str, str]]) -> None:
    for new_file_op in new_files:
        try:
            file_path = new_file_op["file_path"]
            content = new_file_op["content"]
            encoded_content = encode_content(content)

            payload = {
                "message": f"feat: add new file {file_path} from job {job_id}",
                "content": encoded_content,
                "branch": ref
            }

            url = f"https://api.github.com/repos/{owner}/{repo}/contents/{file_path}"
            response = await make_github_request("PUT", url, headers=headers, json=payload)

            if response.status_code in [200, 201]:
                results.append({
                    "file_path": file_path,
                    "status": "success",
                    "message": f"New file {file_path} created successfully"
                })
            else:
                results.append({
                    "file_path": file_path,
                    "status": "failed",
                    "error": response.json().get("message", "Unknown error"),
                    "details": response.text
                })

        except Exception as e:
            results.append({
                "file_path": new_file_op["file_path"],
                "status": "error",
                "error_details": str(e)
            })


async def modify_existing_files(files_to_modify: dict, owner: str, repo: str, ref: str, headers: dict, job_id: str, results: List[Dict[str, str]], modified_files: List[str]) -> None:
    for file_path, operations in files_to_modify.items():
        try:
            current_content, current_sha = await get_file_content(owner, repo, file_path, ref, headers)

            if current_content is None:
                results.append({
                    "file_path": file_path,
                    "status": "error",
                    "message": f"File {file_path} not found"
                })
                continue

            modified_content = apply_file_modifications(current_content, operations)
            encoded_content = encode_content(modified_content)

            payload = {
                "message": f"fix: apply smart corrections from job {job_id}",
                "content": encoded_content,
                "branch": ref,
                "sha": current_sha
            }

            url = f"https://api.github.com/repos/{owner}/{repo}/contents/{file_path}"
            response = await make_github_request("PUT", url, headers=headers, json=payload)

            if response.status_code in [200, 201]:
                results.append({
                    "file_path": file_path,
                    "status": "success",
                    "message": f"File {file_path} modified successfully",
                    "operations_applied": len(operations)
                })
                modified_files.append(file_path)
            else:
                results.append({
                    "file_path": file_path,
                    "status": "failed",
                    "error": response.json().get("message", "Unknown error"),
                    "details": response.text
                })

        except Exception as e:
            results.append({
                "file_path": file_path,
                "status": "error",
                "error_details": str(e)
            })
