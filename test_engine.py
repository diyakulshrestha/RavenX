import subprocess
from pathlib import Path

STEP_TIMEOUT_SECONDS = 300

def _run_docker(repo_dir: Path, relative_path: str, image: str, script: str):
    # Demo-only sandbox settings. For public production use, use disposable hardened VMs.
    workdir = "/workspace" if relative_path == "." else f"/workspace/{relative_path}"
    command = [
        "docker", "run", "--rm",
        "--memory", "1g", "--cpus", "1", "--pids-limit", "128",
        "--network", "bridge",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--entrypoint", "sh",
        "-v", f"{repo_dir}:/workspace",
        "-w", workdir,
        image, "-lc", script
    ]
    try:
        proc = subprocess.run(command, capture_output=True, text=True, timeout=STEP_TIMEOUT_SECONDS)
        return proc.returncode, ((proc.stdout or "") + (proc.stderr or ""))[-10000:]
    except FileNotFoundError:
        return 127, "Docker CLI not found. Install Docker Desktop and make sure it is running."
    except subprocess.TimeoutExpired as exc:
        out = (exc.stdout or "") + (exc.stderr or "")
        if isinstance(out, bytes):
            out = out.decode("utf-8", errors="replace")
        return 124, (out + "\nTimed out after 5 minutes.")[-10000:]

def run_component(repo_dir: Path, component: dict):
    runtime = component["runtime"]
    path = component["path"]
    logs = []
    result = {"component": f"{component['type']} — {path}", "dependency_status": "SKIPPED",
              "tests_status": "SKIPPED", "build_status": "SKIPPED"}

    if runtime == "node":
        rc, out = _run_docker(repo_dir, path, "node:20-slim",
                              "if [ -f package-lock.json ]; then npm ci; else npm install; fi")
        result["dependency_status"] = "PASSED" if rc == 0 else "FAILED"
        logs.append({"stage": f"{path} · Dependencies", "status": result["dependency_status"], "output": out})
        if rc == 0:
            rc, out = _run_docker(repo_dir, path, "node:20-slim",
                                  "node -e \"const p=require('./package.json'); process.exit(p.scripts && p.scripts.test ? 0 : 10)\"")
            if rc == 0:
                rc, out = _run_docker(repo_dir, path, "node:20-slim", "npm test")
                result["tests_status"] = "PASSED" if rc == 0 else "FAILED"
            else:
                result["tests_status"] = "NO_TESTS_FOUND"
                out = "No test script declared in package.json."
            logs.append({"stage": f"{path} · Tests", "status": result["tests_status"], "output": out})

            rc, out = _run_docker(repo_dir, path, "node:20-slim",
                                  "node -e \"const p=require('./package.json'); process.exit(p.scripts && p.scripts.build ? 0 : 10)\"")
            if rc == 0:
                rc, out = _run_docker(repo_dir, path, "node:20-slim", "npm run build")
                result["build_status"] = "PASSED" if rc == 0 else "FAILED"
            else:
                result["build_status"] = "NO_BUILD_SCRIPT"
                out = "No build script declared in package.json."
            logs.append({"stage": f"{path} · Build", "status": result["build_status"], "output": out})

    elif runtime == "maven":
        image = "maven:3.9-eclipse-temurin-17"
        rc, out = _run_docker(repo_dir, path, image, "mvn -B -ntp dependency:go-offline")
        result["dependency_status"] = "PASSED" if rc == 0 else "FAILED"
        logs.append({"stage": f"{path} · Maven dependencies", "status": result["dependency_status"], "output": out})
        if rc == 0:
            rc, out = _run_docker(repo_dir, path, image, "mvn -B -ntp test")
            result["tests_status"] = "PASSED" if rc == 0 else "FAILED"
            logs.append({"stage": f"{path} · Maven tests", "status": result["tests_status"], "output": out})
            rc, out = _run_docker(repo_dir, path, image, "mvn -B -ntp package -DskipTests")
            result["build_status"] = "PASSED" if rc == 0 else "FAILED"
            logs.append({"stage": f"{path} · Maven build", "status": result["build_status"], "output": out})

    elif runtime == "python":
        image = "python:3.11-slim"
        install = "python -m pip install --upgrade pip && if [ -f requirements.txt ]; then pip install -r requirements.txt; elif [ -f pyproject.toml ]; then pip install .; elif [ -f setup.py ]; then pip install .; fi"
        rc, out = _run_docker(repo_dir, path, image, install)
        result["dependency_status"] = "PASSED" if rc == 0 else "FAILED"
        logs.append({"stage": f"{path} · Dependencies", "status": result["dependency_status"], "output": out})
        if rc == 0:
            rc, out = _run_docker(repo_dir, path, image,
                "if find . -maxdepth 4 -type f \\( -name 'test_*.py' -o -name '*_test.py' \\) | grep -q .; then python -m pip install pytest && python -m pytest -q; else echo NO_TESTS_FOUND; exit 10; fi")
            result["tests_status"] = "NO_TESTS_FOUND" if "NO_TESTS_FOUND" in out else ("PASSED" if rc == 0 else "FAILED")
            logs.append({"stage": f"{path} · Tests", "status": result["tests_status"], "output": out})
            result["build_status"] = "PASSED"
            logs.append({"stage": f"{path} · Build", "status": "PASSED", "output": "Python dependency/project installation completed."})

    else:
        logs.append({"stage": f"{path} · Analysis", "status": "UNSUPPORTED",
                     "output": "Project was detected but this runtime is not supported by the current MVP."})
        result["dependency_status"] = result["tests_status"] = result["build_status"] = "UNSUPPORTED"

    return result, logs

def run_checks(repo_dir: Path, analysis: dict):
    components = analysis["components"]
    if not components:
        return {"overall_status": "NOT_SUPPORTED", "dependency_status": "UNSUPPORTED",
                "tests_status": "UNSUPPORTED", "build_status": "UNSUPPORTED",
                "logs": [{"stage": "Analysis", "status": "UNSUPPORTED",
                          "output": "No supported project manifest found within the repository scan depth."}],
                "component_results": []}

    component_results, all_logs = [], []
    for component in components:
        result, logs = run_component(repo_dir, component)
        component_results.append(result)
        all_logs.extend(logs)

    statuses = [r[k] for r in component_results for k in ("dependency_status", "tests_status", "build_status")]
    if "FAILED" in statuses:
        overall = "FAILED"
    elif any(s == "UNSUPPORTED" for s in statuses):
        overall = "PARTIALLY_SUPPORTED"
    elif all(s in {"PASSED", "NO_TESTS_FOUND", "NO_BUILD_SCRIPT", "SKIPPED"} for s in statuses):
        overall = "PASSED" if all(r["dependency_status"] == "PASSED" and
                                  r["tests_status"] in {"PASSED", "NO_TESTS_FOUND"} and
                                  r["build_status"] in {"PASSED", "NO_BUILD_SCRIPT"} for r in component_results) else "PARTIAL"
    else:
        overall = "FAILED"

    def aggregate(key):
        vals = [r[key] for r in component_results]
        if "FAILED" in vals: return "FAILED"
        if "UNSUPPORTED" in vals: return "UNSUPPORTED"
        if all(v == "PASSED" for v in vals): return "PASSED"
        return "MIXED"

    return {
        "overall_status": overall,
        "dependency_status": aggregate("dependency_status"),
        "tests_status": aggregate("tests_status"),
        "build_status": aggregate("build_status"),
        "component_results": component_results,
        "logs": all_logs
    }
