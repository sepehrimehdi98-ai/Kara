from uuid import UUID

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_health_and_request_headers():
    response = TestClient(create_app(Settings())).get("/health")
    assert response.json() == {"status": "ok"}
    assert UUID(response.headers["X-Request-ID"]).version == 4
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Cache-Control"] == "no-store"


def test_request_size_is_enforced():
    client = TestClient(create_app(Settings(max_request_bytes=10)))
    assert client.request("GET", "/health", content="x" * 11).status_code == 413


def test_cors_denies_unlisted_origin():
    client = TestClient(create_app(Settings(cors_origins=["https://approved.example"])))
    assert "access-control-allow-origin" not in client.get(
        "/health", headers={"Origin": "https://other.example"}
    ).headers
    assert client.get("/health", headers={"Origin": "https://approved.example"}).headers[
        "access-control-allow-origin"
    ] == "https://approved.example"


def test_pool_timeout_is_retryable():
    from unittest.mock import Mock

    from sqlalchemy.exc import TimeoutError as PoolTimeout

    app = create_app(Settings())
    app.state.engine = Mock()
    app.state.engine.connect.side_effect = PoolTimeout("internal details")
    with TestClient(app) as client:
        response = client.get("/ready")
        assert response.status_code == 503 and "internal details" not in response.text
        assert client.get("/health").status_code == 200
