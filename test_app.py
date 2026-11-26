from unittest.mock import patch
from app import app


def test_homepage():
    response = app.test_client().get("/")
    assert response.status_code == 200
    assert b"Automated CI/CD Pipeline" in response.data
    assert b"GitHub Account" in response.data


def test_health():
    response = app.test_client().get("/health")
    assert response.status_code == 200

    data = response.get_json()
    assert data["status"] == "healthy"
    assert data["version"] == "3.0"


def test_api_repos():
    mock_repos = [{"name": "ci-cd-pipeline", "full_name": "aishwarya-23-bansal/ci-cd-pipeline"}]
    with patch("app.fetch_owner_repos", return_value=mock_repos):
        response = app.test_client().get("/api/repos?owner=aishwarya-23-bansal")
        assert response.status_code == 200
        data = response.get_json()
        assert data["owner"] == "aishwarya-23-bansal"
        assert data["repos"][0]["name"] == "ci-cd-pipeline"


def test_api_pipeline():
    mock_github = {
        "owner": "aishwarya-23-bansal",
        "repo": "ci-cd-pipeline",
        "deploy_url": "https://automated-cicd-pipeline-t9lc.onrender.com/",
        "latest": {"id": 1, "sha": "3fc14a2", "conclusion": "success"},
        "jobs": {},
        "jobs_list": [{"name": "Run Automated Tests", "conclusion": "success"}],
        "runs": [],
        "commits": [],
    }
    with patch("app.fetch_github_pipeline_data", return_value=mock_github):
        response = app.test_client().get("/api/pipeline?owner=aishwarya-23-bansal&repo=ci-cd-pipeline")
        assert response.status_code == 200
        data = response.get_json()
        assert data["health"]["status"] == "healthy"
        assert data["github"]["latest"]["sha"] == "3fc14a2"
        assert data["github"]["deploy_url"] == "https://automated-cicd-pipeline-t9lc.onrender.com/"


def test_invalid_owner_rejected():
    response = app.test_client().get("/api/repos?owner=bad/owner")
    assert response.status_code == 400
