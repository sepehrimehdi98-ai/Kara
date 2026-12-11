from uuid import UUID, uuid4

import httpx

from app.database import query, scope


def test_session_and_workspace_permissions(client, register_user):
    owner, owner_headers = register_user()
    viewer, viewer_headers = register_user()
    response = client.post("/api/v1/workspaces", headers=owner_headers, json={"name": "Operations"})
    assert response.status_code == 201, response.text
    workspace = response.json()["id"]
    root = f"/api/v1/workspaces/{workspace}"
    assert client.get(root + "/audit", headers=viewer_headers).status_code == 404
    assert client.get("/api/v1/workspaces", headers=viewer_headers).json() == []
    invite = client.post(root + "/invitations", headers=owner_headers,
                         json={"email": viewer["email"], "role": "viewer"})
    assert invite.status_code == 201, invite.text
    token = invite.json()
    assert client.post(root + "/invitations/accept", headers=owner_headers, json=token).status_code == 404
    assert client.post(root + "/invitations/accept", headers=viewer_headers, json=token).status_code == 204
    assert client.post(root + "/invitations/accept", headers=viewer_headers, json=token).status_code == 404
    assert client.get("/api/v1/workspaces", headers=viewer_headers).json()[0]["role"] == "viewer"
    assert client.get(root + "/audit", headers=viewer_headers).status_code == 403
    assert len(client.get(root + "/audit", headers=owner_headers).json()) == 3
    assert client.delete("/api/v1/auth/session", headers=owner_headers).status_code == 204
    assert client.get("/api/v1/workspaces", headers=owner_headers).status_code == 401
    assert client.post("/api/v1/auth/login", json=owner).status_code == 200


def test_runtime_role_has_transaction_scoped_rls(client, register_user):
    _, headers = register_user()
    workspace_ids = [
        UUID(client.post("/api/v1/workspaces", headers=headers, json={"name": label}).json()["id"])
        for label in ["East", "West"]
    ]
    engine = client.app.state.engine
    with engine.begin() as conn:
        assert not query(conn, """
            SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname=current_user
        """).scalar_one()
        assert query(conn, "SELECT id FROM workspaces").all() == []
        scope(conn, workspace_ids[0])
        assert query(conn, "SELECT id FROM workspaces").scalars().all() == [workspace_ids[0]]
        assert query(conn, "SELECT workspace_id FROM audit_events").scalars().all() == [workspace_ids[0]]
    with engine.begin() as conn:
        assert query(conn, "SELECT id FROM workspaces").all() == []


def test_recovery_revokes_sessions_and_token(client, register_user, monkeypatch):
    account, headers = register_user()
    delivery = {}

    def send(url, *, json, timeout):
        delivery.update(json)
        return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr("app.email_delivery.httpx.post", send)
    assert client.post("/api/v1/auth/recovery", json={"email": account["email"]}).status_code == 202
    payload = {"token": delivery["token"], "password": "Different-password-51"}
    assert client.post("/api/v1/auth/reset", json=payload).status_code == 204
    assert client.post("/api/v1/auth/reset", json=payload).status_code == 400
    assert client.get("/api/v1/workspaces", headers=headers).status_code == 401
    assert client.post("/api/v1/auth/login", json=account).status_code == 401
    assert client.post("/api/v1/auth/login",
                       json=account | {"password": payload["password"]}).status_code == 200


def test_rate_limit_survives_failed_login_transactions(client):
    account = {"email": f"{uuid4()}@example.test", "password": "Synthetic-password-42"}
    for _ in range(10):
        assert client.post("/api/v1/auth/login", json=account).status_code == 401
    response = client.post("/api/v1/auth/login", json=account)
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "60"


def test_owner_can_revoke_workspace_membership(client, register_user):
    _, owner = register_user()
    viewer_account, viewer = register_user()
    created = client.post("/api/v1/workspaces", headers=owner, json={"name": "Operations"})
    root = f"/api/v1/workspaces/{created.json()['id']}"
    invite = client.post(root + "/invitations", headers=owner,
                         json={"email": viewer_account["email"], "role": "viewer"}).json()
    assert client.post(root + "/invitations/accept", headers=viewer, json=invite).status_code == 204
    members = client.get(root + "/members", headers=owner).json()
    target = next(member for member in members if member["role"] == "viewer")
    assert client.delete(root + f"/members/{target['user_id']}", headers=owner).status_code == 204
    assert client.get("/api/v1/workspaces", headers=viewer).json() == []


def test_verified_mode_requires_fresh_login_after_email_ownership(client, monkeypatch):
    settings = client.app.state.settings
    monkeypatch.setattr(settings, "require_verified_email", True)
    delivery = {}

    def send(url, *, json, timeout):
        delivery.update(json)
        return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr("app.email_delivery.httpx.post", send)
    root = "/api/v1/auth"
    account = {"email": f"{uuid4()}@example.test", "password": "Synthetic-password-42"}
    response = client.post(root + "/register", json=account)
    assert response.status_code == 201
    assert response.json() == {"verification_required": True}
    assert client.post(root + "/login", json=account).status_code == 403
    assert client.post(root + "/email-verification/request", json=account).status_code == 202
    assert delivery["email"] == account["email"]
    assert delivery["purpose"] == "verify_email"
    first_code = delivery["token"]
    assert client.post(root + "/email-verification/request", json=account).status_code == 202
    assert first_code != delivery["token"]
    confirm = root + "/email-verification/confirm"
    assert client.post(confirm, json={"token": first_code}).status_code == 400
    assert client.post(confirm, json={"token": delivery["token"]}).status_code == 204
    assert client.post(confirm, json={"token": delivery["token"]}).status_code == 400
    assert client.post(root + "/login", json=account).status_code == 200

def test_verification_revokes_preexisting_session(client, register_user, monkeypatch):
    legacy_account, headers = register_user()
    monkeypatch.setattr(client.app.state.settings, "require_verified_email", True)
    delivery = {}

    def send(url, *, json, timeout):
        delivery.update(json)
        return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr("app.email_delivery.httpx.post", send)
    assert client.get("/api/v1/workspaces", headers=headers).status_code == 401
    root = "/api/v1/auth/email-verification"
    assert client.post(root + "/request", json=legacy_account).status_code == 202
    assert client.post(root + "/confirm", json={"token": delivery["token"]}).status_code == 204
    assert client.get("/api/v1/workspaces", headers=headers).status_code == 401
