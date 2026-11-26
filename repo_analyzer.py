import re
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlparse

GIT_TIMEOUT_SECONDS = 60
MAX_SCAN_DEPTH = 5
SKIP_DIRS = {".git", "node_modules", "target", "build", "dist", ".venv", "venv"}

def validate_github_url(url: str) -> None:
    if not url:
        raise ValueError("Please enter a GitHub repository URL.")
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.netloc.lower() not in {"github.com", "www.github.com"}:
        raise ValueError("Only HTTPS URLs from github.com are supported.")
    parts = [p for p in parsed.path.strip("/").split("/") if p]
    if len(parts) != 2:
        raise ValueError("Enter a URL in this format: https://github.com/owner/repository")
    if not all(re.fullmatch(r"[A-Za-z0-9_.-]+", p) for p in parts):
        raise ValueError("The repository URL contains unsupported characters.")

@contextmanager
def clone_repository(url: str):
    validate_github_url(url)
    temp_dir = tempfile.mkdtemp(prefix="universal-cicd-")
    target = Path(temp_dir) / "repo"
    try:
        proc = subprocess.run(
            ["git", "clone", "--depth", "1", "--no-tags", "--", url, str(target)],
            capture_output=True, text=True, timeout=GIT_TIMEOUT_SECONDS
        )
        if proc.returncode != 0:
            message = (proc.stderr or proc.stdout or "Git clone failed.")[-2500:]
            raise RuntimeError(
                "Could not clone repository. Check that it is public and the URL is correct.\n" + message
            )
        yield target
    except subprocess.TimeoutExpired:
        raise TimeoutError("Repository cloning timed out after 60 seconds.")
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)

def discover_projects(repo_dir: Path):
    components = []
    for current, dirs, files in __import__("os").walk(repo_dir):
        current_path = Path(current)
        depth = len(current_path.relative_to(repo_dir).parts)
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        if depth > MAX_SCAN_DEPTH:
            dirs[:] = []
            continue

        file_set = set(files)
        rel = current_path.relative_to(repo_dir).as_posix()
        rel = "." if rel == "." else rel

        if "pom.xml" in file_set:
            components.append({"path": rel, "type": "Java Maven", "runtime": "maven"})
        elif "package.json" in file_set:
            components.append({"path": rel, "type": "Node.js", "runtime": "node"})
        elif file_set.intersection({"requirements.txt", "pyproject.toml", "Pipfile", "setup.py"}):
            components.append({"path": rel, "type": "Python", "runtime": "python"})
        elif "build.gradle" in file_set or "build.gradle.kts" in file_set:
            components.append({"path": rel, "type": "Java Gradle", "runtime": "unsupported"})

    return components

def analyze_repository(repo_dir: Path) -> dict:
    components = discover_projects(repo_dir)
    top_files = sorted(p.name for p in repo_dir.iterdir() if p.is_file())
    if components:
        project_type = " + ".join(f"{c['type']} ({c['path']})" for c in components)
    else:
        project_type = "Unknown"

    return {
        "project_type": project_type,
        "components": components,
        "detected_files": top_files
    }
