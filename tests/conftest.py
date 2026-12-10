import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture
def client():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL requires a migrated PostgreSQL test database")
    app = create_app(Settings(database_url=url, recovery_webhook_url="https://delivery.example"))
    with TestClient(app, client=(str(uuid4()), 50000)) as http:
        assert http.get("/ready").status_code == 200
        yield http
    app.state.engine.dispose()


@pytest.fixture
def register_user(client):
    def register():
        account = {"email": f"{uuid4()}@example.test", "password": "Synthetic-password-42"}
        response = client.post("/api/v1/auth/register", json=account)
        assert response.status_code == 201, response.text
        headers = {"Authorization": f"Bearer {response.json()['token']}"}
        return account, headers
    return register
