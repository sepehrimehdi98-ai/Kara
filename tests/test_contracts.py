import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_openapi_artifact_matches_runtime_and_declares_security():
    client = TestClient(create_app(Settings()))
    openapi = client.get("/openapi.json").json()
    assert openapi == json.loads(Path("contracts/openapi.json").read_text())
    root = "/api/v1/workspaces/{workspace_id}"
    assert openapi["paths"][root]["get"]["security"] == [{"SessionBearer": []}]
    assert openapi["paths"][root + "/integrations/access/dataset"]["get"]["security"] == [
        {"IntegrationBearer": []}
    ]


def test_validation_error_excludes_submitted_password_and_matches_request_id(client):
    response = client.post("/api/v1/auth/register", json={"email": "invalid", "password": "short123"})
    assert response.status_code == 422
    assert "short123" not in response.text
    assert response.json()["request_id"] == response.headers["X-Request-ID"]
    assert {tuple(error["location"]) for error in response.json()["errors"]} == {
        ("body", "email"), ("body", "password"),
    }
