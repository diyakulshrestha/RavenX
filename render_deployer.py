
import os
import requests
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(dotenv_path=Path(__file__).parent / ".env")

RENDER_API_KEY = os.getenv("RENDER_API_KEY")
BASE_URL = "https://api.render.com/v1"


class RenderDeployer:
    def __init__(self):
        if not RENDER_API_KEY:
            raise RuntimeError("RENDER_API_KEY missing from .env")

        self.headers = {
            "Authorization": f"Bearer {RENDER_API_KEY}",
            "Content-Type": "application/json",
        }

    def get_owner_id(self):
        response = requests.get(
            f"{BASE_URL}/owners",
            headers=self.headers,
            timeout=30,
        )
        response.raise_for_status()
        owners = response.json()

        if not owners:
            raise RuntimeError("No Render workspace found.")

        owner = owners[0].get("owner", owners[0])
        return owner["id"]

    def create_service(self, payload):
        response = requests.post(
            f"{BASE_URL}/services",
            headers=self.headers,
            json=payload,
            timeout=60,
        )

        if not response.ok:
            raise RuntimeError(
                f"Render error {response.status_code}: "
                f"{response.text[:1500]}"
            )

        return response.json()

    def deploy_frontend(self, repo_url, owner_id, name, root_dir,
                        build_command, publish_path):
        payload = {
            "type": "static_site",
            "name": name,
            "ownerId": owner_id,
            "repo": repo_url,
            "autoDeployTrigger": "commit",
            "rootDir": root_dir,
            "serviceDetails": {
                "buildCommand": build_command,
                "publishPath": publish_path,
            },
        }

        return self.create_service(payload)

    def deploy_docker_backend(self, repo_url, owner_id, name,
                              root_dir, dockerfile_path):
        payload = {
            "type": "web_service",
            "name": name,
            "ownerId": owner_id,
            "repo": repo_url,
            "autoDeployTrigger": "commit",
            "rootDir": root_dir,
            "serviceDetails": {
                "runtime": "docker",
                "dockerContext": root_dir,
                "dockerfilePath": dockerfile_path,
                "plan": "free",
                "region": "singapore",
            },
        }

        return self.create_service(payload)
