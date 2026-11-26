
import os
import json
import secrets
from pathlib import Path

from flask import Flask, jsonify, render_template, request

from repo_analyzer import (
    validate_github_url,
    clone_repository,
    analyze_repository,
)
from test_engine import run_checks
from render_deployer import RenderDeployer

app = Flask(__name__)


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/health")
def health():
    return jsonify({
        "status": "ok",
        "service": "Universal CI/CD Platform"
    })


@app.post("/api/check")
def check_repository():
    payload = request.get_json(silent=True) or {}
    repo_url = (payload.get("repo_url") or "").strip()

    try:
        validate_github_url(repo_url)

        with clone_repository(repo_url) as repo_dir:
            analysis = analyze_repository(repo_dir)
            result = run_checks(repo_dir, analysis)

            result["repository"] = repo_url
            result["project_type"] = analysis["project_type"]
            result["components"] = analysis["components"]
            result["detected_files"] = analysis["detected_files"]
            result["deployment_ready"] = (
                result["overall_status"] == "PASSED"
            )
            result["note"] = (
                "Passing checks do not guarantee deployment. "
                "Environment variables, databases, secrets and "
                "hosting configuration may still be required."
            )

            return jsonify(result)

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except TimeoutError as exc:
        return jsonify({"error": str(exc)}), 408
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 500
    except Exception:
        app.logger.exception("Pipeline error")
        return jsonify({"error": "Unexpected pipeline error."}), 500


@app.post("/api/deploy")
def deploy_repository():
    payload = request.get_json(silent=True) or {}
    repo_url = (payload.get("repo_url") or "").strip()

    try:
        validate_github_url(repo_url)

        with clone_repository(repo_url) as repo_dir:
            analysis = analyze_repository(repo_dir)
            checks = run_checks(repo_dir, analysis)

            if checks["overall_status"] != "PASSED":
                return jsonify({
                    "status": "BLOCKED",
                    "message": "Repository checks must pass before deployment.",
                    "checks": checks
                }), 400

            deployer = RenderDeployer()
            owner_id = deployer.get_owner_id()
            results = []

            for component in analysis["components"]:
                path = component["path"]
                suffix = secrets.token_hex(3)

                if component["runtime"] == "node":
                    package_file = Path(repo_dir) / path / "package.json"

                    if not package_file.exists():
                        continue

                    package = json.loads(package_file.read_text())
                    scripts = package.get("scripts", {})

                    if "build" not in scripts:
                        continue

                    dependencies = {
                        **package.get("dependencies", {}),
                        **package.get("devDependencies", {})
                    }

                    publish_path = (
                        "dist" if "vite" in dependencies else "build"
                    )

                    service = deployer.deploy_frontend(
                        repo_url=repo_url,
                        owner_id=owner_id,
                        name=f"ucicd-{Path(path).name}-frontend-{suffix}",
                        root_dir=path,
                        build_command="npm ci && npm run build",
                        publish_path=publish_path
                    )

                    results.append({
                        "component": path,
                        "type": "Frontend",
                        "service": service
                    })

                elif component["runtime"] == "maven":
                    dockerfile = Path(repo_dir) / path / "Dockerfile"

                    if not dockerfile.exists():
                        continue

                    service = deployer.deploy_docker_backend(
                        repo_url=repo_url,
                        owner_id=owner_id,
                        name=f"ucicd-{Path(path).name}-backend-{suffix}",
                        root_dir=path,
                        dockerfile_path="Dockerfile"
                    )

                    results.append({
                        "component": path,
                        "type": "Backend",
                        "service": service,
                        "configuration_warning": (
                            "Configure MongoDB, JWT_SECRET and other "
                            "required application environment variables."
                        )
                    })

            if not results:
                return jsonify({
                    "status": "BLOCKED",
                    "message": "No supported deployable components found."
                }), 400

            return jsonify({
                "status": "SUBMITTED",
                "message": "Render service creation requests submitted.",
                "deployments": results
            })

    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        app.logger.exception("Deployment failed")
        return jsonify({"error": str(exc)}), 500


if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=int(os.environ.get("PORT", "5001")),
        debug=False
    )
