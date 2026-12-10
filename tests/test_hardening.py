from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.config import Settings
from app.main import create_app


def test_database_outage_preserves_liveness_and_correlated_errors(client, monkeypatch):
    engine = client.app.state.engine

    def unavailable():
        raise OperationalError("SELECT secret_data", {}, OSError("sensitive connection details"))

    monkeypatch.setattr(engine, "connect", unavailable)
    assert client.get("/health").status_code == 200
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json()["request_id"] == response.headers["X-Request-ID"]
    assert "secret_data" not in response.text
    assert "sensitive" not in response.text


def test_unexpected_api_failure_has_safe_error():
    app = create_app(Settings())

    @app.get("/synthetic-failure")
    def fail():
        raise RuntimeError("sensitive test value")

    response = TestClient(app).get("/synthetic-failure")
    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error",
                               "request_id": response.headers["X-Request-ID"]}


def test_concurrent_record_updates_cannot_overwrite_version(client, register_user):
    _, headers = register_user()
    ws = client.post("/api/v1/workspaces", headers=headers, json={"name": "Concurrency"}).json()["id"]
    root = f"/api/v1/workspaces/{ws}/datasets"
    dataset = client.post(root, headers=headers, json={"name": "Counters", "fields": [
        {"key": "amount", "type": "numeric"},
    ]}).json()["id"]
    records = f"{root}/{dataset}/records"
    record = client.post(records, headers=headers, json={"data": {"amount": 1}}).json()["id"]

    def update(value):
        return client.patch(f"{records}/{record}", headers=headers,
                            json={"data": {"amount": value}, "version": 1}).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(update, [2, 3])) == [200, 409]
