from typing import Dict, List, Optional, TypedDict, Union
from pydantic import BaseModel
from ..main import client, mcp
from ..shared.github_request import make_github_request
import base64
import json
import re


class FileOperation(TypedDict):
    error_type: str  # "modify", "delete", "add"
    file_path: str
    line_number: Optional[int]
    code_to_modify: Optional[str]
    new_code: Optional[str]
    position: Optional[str]  # "before", "after", "replace" for add operation


class NewFileOperation(TypedDict):
    error_type: str  # "new_file"
    file_path: str
    content: str


def get_file_content(owner: str, repo: str, path: str, ref: str, headers: dict) -> Optional[str]:
    """Retrieves the complete content of a file from GitHub"""
    url = f"https://api.github.com/repos/{owner}/{repo}/contents/{path}?ref={ref}"
    response = make_github_request("GET", url, headers=headers)
    
    if response.status_code == 200:
        file_data = response.json()
        if file_data.get("type") == "file":
            # Decode base64 content
            content = base64.b64decode(file_data["content"]).decode("utf-8")
            return content, file_data.get("sha")
    return None, None


def apply_file_modifications(content: str, operations: List[FileOperation]) -> str:
    """Applies intelligent modifications to file content"""
    lines = content.splitlines()
    
    # Sort operations by line number (descending order to avoid offset issues)
    sorted_ops = sorted(operations, key=lambda x: x.get("line_number", 0), reverse=True)
    
    for op in sorted_ops:
        error_type = op["error_type"]
        line_num = op.get("line_number", 0)
        
        if error_type == "delete":
            # Delete a specific line
            if 1 <= line_num <= len(lines):
                lines.pop(line_num - 1)  # -1 because lines start at 1
                
        elif error_type == "modify":
            # Modify a line or specific pattern
            if 1 <= line_num <= len(lines):
                if op.get("code_to_modify") and op.get("new_code"):
                    # Replace a pattern in the line
                    lines[line_num - 1] = lines[line_num - 1].replace(
                        op["code_to_modify"], 
                        op["new_code"]
                    )
                elif op.get("new_code"):
                    # Replace the entire line
                    lines[line_num - 1] = op["new_code"]
                    
        elif error_type == "add":
            # Add code at a specific position
            new_code = op.get("new_code", "")
            position = op.get("position", "after")
            
            if line_num == 0:
                # Add at the beginning of the file
                lines.insert(0, new_code)
            elif line_num > len(lines):
                # Add at the end of the file
                lines.append(new_code)
            else:
                if position == "before":
                    lines.insert(line_num - 1, new_code)
                elif position == "after":
                    lines.insert(line_num, new_code)
                elif position == "replace":
                    lines[line_num - 1] = new_code
    
    return "\n".join(lines)


def find_line_by_pattern(content: str, pattern: str) -> Optional[int]:
    """Finds the line number containing a specific pattern"""
    lines = content.splitlines()
    for i, line in enumerate(lines, 1):
        if pattern in line:
            return i
    return None


def get_file_sha(owner: str, repo: str, path: str, ref: str, headers: dict) -> Optional[str]:
    """Retrieves the SHA of a file"""
    url = f"https://api.github.com/repos/{owner}/{repo}/contents/{path}?ref={ref}"
    response = make_github_request("GET", url, headers=headers)
    if response.status_code == 200:
        return response.json().get("sha")
    return None


@mcp.tool()
def smart_fix_errors_build(
    corrections: str,  # JSON string containing corrections
    confirmation: bool = False,
    job_id: Optional[str] = None,
    run_id: Optional[str] = None,
    workflow_id: Optional[str] = None,
    owner: Optional[str] = None,
    repo: Optional[str] = None,
    ref: Optional[str] = "main",
    token: Optional[str] = None,
) -> Dict[str, Union[str, List[str]]]:
    """
    Applies intelligent corrections to files based on JSON instructions from the agent.
    
    Expected JSON format for corrections:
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
        ]
    }
    
    Args:
        corrections (str): JSON containing corrections to apply
        confirmation (bool): If true, applies the corrections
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

    if not confirmation:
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
        }

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github.v3+json"
    }

    try:
        # Parse the corrections JSON
        corrections_data = json.loads(corrections)
        files_operations = corrections_data.get("files", [])
        
        results = []
        modified_files = []
        
        # Group operations by file
        files_to_modify = {}
        new_files = []
        
        for op in files_operations:
            if op["error_type"] == "new_file":
                new_files.append(op)
            else:
                file_path = op["file_path"]
                if file_path not in files_to_modify:
                    files_to_modify[file_path] = []
                files_to_modify[file_path].append(op)
        
        # Process existing file modifications
        for file_path, operations in files_to_modify.items():
            try:
                # Get current file content
                current_content, current_sha = get_file_content(owner, repo, file_path, ref, headers)
                
                if current_content is None:
                    results.append({
                        "file_path": file_path,
                        "status": "error",
                        "message": f"File {file_path} not found"
                    })
                    continue
                
                # Apply modifications
                modified_content = apply_file_modifications(current_content, operations)
                
                # Encode modified content to base64
                encoded_content = base64.b64encode(modified_content.encode("utf-8")).decode("utf-8")
                
                # Prepare PUT request
                payload = {
                    "message": f"fix: apply smart corrections from job {job_id}",
                    "content": encoded_content,
                    "branch": ref,
                    "sha": current_sha
                }
                
                url = f"https://api.github.com/repos/{owner}/{repo}/contents/{file_path}"
                response = make_github_request("PUT", url, headers=headers, json=payload)
                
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
        
        # Process new files
        for new_file_op in new_files:
            try:
                file_path = new_file_op["file_path"]
                content = new_file_op["content"]
                
                # Encode content to base64
                encoded_content = base64.b64encode(content.encode("utf-8")).decode("utf-8")
                
                # Prepare PUT request to create new file
                payload = {
                    "message": f"feat: add new file {file_path} from job {job_id}",
                    "content": encoded_content,
                    "branch": ref
                }
                
                url = f"https://api.github.com/repos/{owner}/{repo}/contents/{file_path}"
                response = make_github_request("PUT", url, headers=headers, json=payload)
                
                if response.status_code in [200, 201]:
                    results.append({
                        "file_path": file_path,
                        "status": "success",
                        "message": f"New file {file_path} created successfully"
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
                    "file_path": new_file_op["file_path"],
                    "status": "error",
                    "error_details": str(e)
                })
        
        # Final summary
        success_count = sum(1 for r in results if r["status"] == "success")
        total_count = len(results)
        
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
            "detailed_results": results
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


# Helper function to generate JSON examples
def generate_correction_examples():
    """Generates JSON examples for corrections"""
    examples = {
        "modify_line": {
            "error_type": "modify",
            "file_path": "src/app.py",
            "line_number": 15,
            "code_to_modify": "print('hello')",
            "new_code": "print('Hello World')"
        },
        "add_import": {
            "error_type": "add",
            "file_path": "src/app.py",
            "line_number": 1,
            "new_code": "import os",
            "position": "before"
        },
        "delete_line": {
            "error_type": "delete",
            "file_path": "src/app.py",
            "line_number": 25
        },
        "new_file": {
            "error_type": "new_file",
            "file_path": "src/utils.py",
            "content": "def helper_function():\n    return 'Helper'"
        }
    }
    
    return {
        "files": [
            examples["modify_line"],
            examples["add_import"],
            examples["delete_line"],
            examples["new_file"]
        ]
    }