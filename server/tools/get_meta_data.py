from ..shared.github_request import make_github_request
import httpx
from typing import Dict, Optional

async def fetch_repo_metadata(
        owner: str, 
        repo: str, 
        token: str,
        branch: Optional[str] = None) -> Dict[str, str]:
    """
    Fetches metadata and project structure from a GitHub repository, optionally for a specific branch.

    This tool retrieves key information from a GitHub repository such as the primary programming language,
    build system, presence of Dockerfile and test directories, as well as an inferred structure of the repository.

    Args:
        owner (str): The GitHub username or organization name that owns the repository.
        repo (str): The name of the repository.
        token (str): A GitHub personal access token with access to the repository.
        branch (Optional[str]): The specific branch to analyze (defaults to default branch if None).

    Returns:
        Dict[str, str]: A dictionary containing:
            - language (str): Detected programming language (e.g., 'python', 'nodejs', etc.)
            - build_system (str): Detected build tool (e.g., 'pip', 'npm', 'maven', etc.)
            - has_tests (bool): True if a test directory is found, else False.
            - has_docker (bool): True if a Dockerfile is present, else False.
            - ci_hint (List[str]): Suggestions for CI pipeline components (e.g., ['docker']).
            - structure (List[str]): A flat list representing the file and folder structure of the repo (e.g., ['src/code/page1.java', 'test/test.java']).
    """

    headers = {
        "Authorization": f"token {token}",
        "Accept": "application/vnd.github.v3+json"
    }

    # Get default branch if none specified
    if branch is None:
        repo_info_url = f"https://api.github.com/repos/{owner}/{repo}"
        try:
            response = await make_github_request("GET", repo_info_url, headers)
            repo_info = response.json()
            branch = repo_info.get("default_branch", "main")
        except httpx.HTTPStatusError:
            branch = "main"  # fallback

    base_url = f"https://api.github.com/repos/{owner}/{repo}/contents/"
    params = {"ref": branch} if branch else None

    metadata = {
        "language": "unknown",
        "build_system": "unknown",
        "has_tests": False,
        "has_docker": False,
        "ci_hint": [],
        "structure": "",
        "branch": branch  # Add branch info to metadata
    }

    tree_lines = []

    async def explore_dir(path: str, prefix: str = ""):
        try:
            url = f"https://api.github.com/repos/{owner}/{repo}/contents/{path}"
            response = await make_github_request("GET", url, headers, params=params)
            items = response.json()

            for item in items:
                item_type = item["type"]
                item_path = item["path"]
                name = item["name"]

                tree_lines.append(f"{prefix}{name}")

                if item_type == "dir":
                    await explore_dir(item_path, prefix + "  ")

        except httpx.HTTPStatusError:
            pass

    try:
        response = await make_github_request("GET", base_url, headers, params=params)
        contents = response.json()
        filenames = [item["name"] for item in contents]

        if "requirements.txt" in filenames or "pyproject.toml" in filenames:
            metadata["language"] = "python"
            metadata["build_system"] = "pip"

        elif "package.json" in filenames:
            metadata["language"] = "nodejs"
            metadata["build_system"] = "npm"

        elif "pom.xml" in filenames:
            metadata["language"] = "java"
            metadata["build_system"] = "maven"

        elif "build.gradle" in filenames:
            metadata["language"] = "java"
            metadata["build_system"] = "gradle"

        if "Dockerfile" in filenames:
            metadata["has_docker"] = True
            metadata["ci_hint"].append("docker")

        # Test folder detection
        test_dirs = ["tests", "test", "__tests__"]
        for test_dir in test_dirs:
            test_url = f"https://api.github.com/repos/{owner}/{repo}/contents/{test_dir}"
            try:
                test_response = await make_github_request("GET", test_url, headers, params=params)
                if test_response.status_code == 200:
                    metadata["has_tests"] = True
                    break
            except httpx.HTTPStatusError:
                continue

        # Generate complete tree structure
        await explore_dir("")  # "" = root
        metadata["structure"] = "\n".join(tree_lines)

    except httpx.HTTPStatusError as e:
        print(f"[ERROR] Unable to read repository: {e}")
    except Exception as e:
        print(f"[EXCEPTION] {e}")

    return metadata