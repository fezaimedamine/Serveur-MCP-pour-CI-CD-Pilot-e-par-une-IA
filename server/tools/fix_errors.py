import asyncio
import base64
import json
from typing import Dict, List, Optional, TypedDict, Union, Any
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


def apply_file_modifications(content: str, operations: List[Dict[str, Any]]) -> str:
    """Modifies the content of a file based on a list of operations with YAML support"""
    lines = content.splitlines()
    
    # Validate and pre-process operations
    validated_ops = []
    for op in operations:
        try:
            # Ensure line_number is either None or positive integer
            line_num = op.get("line_number")
            if line_num is not None:
                line_num = int(line_num)
                if line_num < 0:
                    continue  # Skip invalid line numbers
            validated_op = {
                "error_type": op["error_type"],
                "line_number": line_num,
                "code_to_modify": op.get("code_to_modify"),
                "new_code": op.get("new_code", ""),
                "position": op.get("position", "after").lower()
            }
            validated_ops.append(validated_op)
        except (ValueError, KeyError):
            continue  # Skip malformed operations

    # Sort operations safely
    sorted_ops = sorted(
        validated_ops,
        key=lambda x: x["line_number"] if x["line_number"] is not None else float('inf'),
        reverse=True
    )

    for op in sorted_ops:
        error_type = op["error_type"]
        line_num = op["line_number"]

        try:
            if error_type == "delete":
                if line_num is not None and 1 <= line_num <= len(lines):
                    lines.pop(line_num - 1)

            elif error_type == "modify":
                if line_num is not None and 1 <= line_num <= len(lines):
                    current_line = lines[line_num - 1]
                    if op["code_to_modify"] and op["code_to_modify"] in current_line:
                        lines[line_num - 1] = current_line.replace(
                            op["code_to_modify"], 
                            op["new_code"]
                        )
                    else:
                        lines[line_num - 1] = op["new_code"]

            elif error_type == "add":
                new_code = op["new_code"]
                if line_num is None:
                    lines.append(new_code)
                elif line_num <= 0:
                    lines.insert(0, new_code)
                elif line_num > len(lines):
                    lines.append(new_code)
                else:
                    if op["position"] == "before":
                        lines.insert(line_num - 1, new_code)
                    elif op["position"] == "after":
                        lines.insert(line_num, new_code)
                    elif op["position"] == "replace":
                        lines[line_num - 1] = new_code

        except (IndexError, TypeError):
            continue  # Skip operations that fail during execution

    # Preserve YAML formatting (keep empty lines if they existed)
    return "\n".join(lines) + ("\n" if content.endswith("\n") else "")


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



async def smart_fix_errors_build_test(
    corrections: str,  # JSON string containing corrections
    confirmation: bool = False,
    job_id: Optional[str] = None,
    run_id: Optional[str] = None,
    workflow_id: Optional[str] = None,
    owner: Optional[str] = None,
    repo: Optional[str] = None,
    ref: Optional[str] = "main",
    token: Optional[str] = None,
    debug: bool = False
) -> Dict[str, Union[str, List[str]]]:
    """
    Applies intelligent corrections to files based on JSON instructions from the agent.
    
    Expected JSON format (give this json on str) for corrections:
    {
        "files": [
            {
                "error_type": "modify",
                "file_path": "src/app.py",
                "line_number": 15,
                "code_to_modify": "print('hello')",
                "new_code": "print('Hello World')"
            },
            {
                "error_type": "add",
                "file_path": "src/app.py",
                "line_number": 10,
                "new_code": "import os",
                "position": "before"
            },
            {
                "error_type": "delete",
                "file_path": "src/app.py",
                "line_number": 25
            },
            {
                "error_type": "new_file",
                "file_path": "src/new_module.py",
                "content": "def hello():\n    return 'Hello'"
            }
            ,{
                "error_type": "new_file",
                "file_path": ".env.example",
                "content": "DATABASE_URL=\n"
            },
            {
                "error_type": "new_file",
                "file_path": "package.json",
                "content": "{\n  \"devDependencies\": {\n    \"jest-junit\": \"*\"\n  }\n}"
            },
            {
                "error_type": "new_file",
                "file_path": "package.json",
                "content": "{\n  \"scripts\": {\n    \"test\": \"jest --ci\"\n  }\n}"
            }
        ]
    }
    
    Args:
        corrections (str): JSON containing corrections to apply
        job_id, run_id, workflow_id: Job identifiers
        owner, repo, ref: GitHub repository information
        token (str): GitHub authentication token
    
    Returns:
        dict: Operation result with modification details
    """
    if not token:
        return {"error": "GitHub token is required", "status": "invalid_token"}

    if not owner or not repo:
        return {"error": "Owner and repo are required", "status": "missing_parameters"}

    if not job_id or not run_id or not workflow_id:
        return {"error": "Job ID, Run ID, and Workflow ID are required", "status": "missing_parameters"}

    """#if not confirmation:
        return {
            "job_id": job_id,
            "run_id": run_id,
            "workflow_id": workflow_id,
            "owner": owner,
            "repo": repo,
            "ref": ref,
            "status": "pending",
            "message": "Corrections awaiting confirmation",
            "preview": "Use confirmation=True to apply modifications"
        }"""

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github.v3+json"
    }

    try:
        corrections_data = json.loads(corrections)
        files_operations = corrections_data.get("files", [])

        results = []
        modified_files = []

        files_to_modify = {}
        new_files = []

        for op in files_operations:
            if not isinstance(op, dict) or "error_type" not in op:
                continue 
            if op["error_type"] == "new_file":
                new_files.append(op)
            else:
                file_path = op["file_path"]
                files_to_modify.setdefault(file_path, []).append(op)

        # these operations are run concurrently
        await asyncio.gather(
            modify_existing_files(files_to_modify, owner, repo, ref, headers, job_id, results, modified_files),
            generate_new_files(new_files, owner, repo, ref, headers, job_id, results)
        )

        success_count = sum(1 for r in results if r["status"] == "success")
        total_count = len(results)

        if debug:
            print(f"Results: {json.dumps(results, indent=2)}")

        return {
            "job_id": job_id,
            "run_id": run_id,
            "workflow_id": workflow_id,
            "owner": owner,
            "repo": repo,
            "ref": ref,
            "status": "completed",
            "summary": f"{success_count}/{total_count} operations successful",
            "modified_files": modified_files,
            "detailed_results": json.dumps(results)
        }

    except json.JSONDecodeError as e:
        return {
            "status": "error",
            "error": "Invalid JSON format",
            "error_details": str(e)
        }
    except Exception as e:
        return {
            "status": "error",
            "error_details": str(e)
        }
