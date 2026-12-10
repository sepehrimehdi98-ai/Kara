import secrets
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from app.data_studio import DatasetView, dataset
from app.database import query, scope
from app.identity import DB, Actor, audit, auth_rate, digest, membership
from app.reports import Report, report_by_id

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/integrations", tags=["Integrations"])


class KeyInput(BaseModel):
    dataset_id: UUID
    label: str = Field(min_length=1, max_length=120, pattern=r"\S")
    expires_in_days: int = Field(default=30, ge=1, le=90)


class KeyView(BaseModel):
    id: UUID
    dataset_id: UUID
    label: str
    expires_at: datetime
    revoked_at: datetime | None


class KeyIssued(KeyView):
    token: str


@router.post("/keys", status_code=201)
def issue_key(workspace_id: UUID, req: KeyInput, conn: DB, user: Actor) -> KeyIssued:
    membership(conn, workspace_id, user, {"owner"})
    dataset(conn, workspace_id, req.dataset_id)
    raw = "bi_" + secrets.token_urlsafe(32)
    row = query(conn, """
        INSERT INTO integration_keys(workspace_id,dataset_id,digest,label,created_by,expires_at)
        VALUES (:ws,:ds,:digest,:label,:actor,now()+:days*interval '1 day')
        RETURNING id,dataset_id,label,expires_at,revoked_at
    """, ws=workspace_id, ds=req.dataset_id, digest=digest(raw), label=req.label,
        actor=user, days=req.expires_in_days).mappings().one()
    audit(conn, workspace_id, user, "integration.created")
    return KeyIssued(token=raw, **row)


@router.get("/keys")
def list_keys(workspace_id: UUID, conn: DB, user: Actor) -> list[KeyView]:
    membership(conn, workspace_id, user, {"owner"})
    return [KeyView(**row) for row in query(conn, """
        SELECT id,dataset_id,label,expires_at,revoked_at FROM integration_keys
        WHERE workspace_id=:ws ORDER BY expires_at DESC,id LIMIT 100
    """, ws=workspace_id).mappings()]


@router.delete("/keys/{key_id}", status_code=204)
def revoke_key(workspace_id: UUID, key_id: UUID, conn: DB, user: Actor):
    membership(conn, workspace_id, user, {"owner"})
    changed = query(conn, """
        UPDATE integration_keys SET revoked_at=now()
        WHERE workspace_id=:ws AND id=:id AND revoked_at IS NULL
        RETURNING id
    """, ws=workspace_id, id=key_id).scalar_one_or_none()
    if changed:
        audit(conn, workspace_id, user, "integration.revoked")


class IntegrationEvent(BaseModel):
    id: int
    action: str
    occurred_at: datetime


@router.get("/keys/{key_id}/events")
def integration_events(workspace_id: UUID, key_id: UUID, conn: DB, user: Actor) -> list[IntegrationEvent]:
    membership(conn, workspace_id, user, {"owner"})
    return [IntegrationEvent(**row) for row in query(conn, """
        SELECT id,action,occurred_at FROM integration_events WHERE workspace_id=:ws AND key_id=:id
        ORDER BY id DESC LIMIT 100
    """, ws=workspace_id, id=key_id).mappings()]


integration_security = HTTPBearer(auto_error=False, scheme_name="IntegrationBearer")


def key_access(workspace_id: UUID, conn: DB, request: Request,
               auth: Annotated[HTTPAuthorizationCredentials | None, Security(integration_security)]) -> KeyView:
    raw = auth.credentials if auth else ""
    if not raw.startswith("bi_") or len(raw) != 46:
        raise HTTPException(401, "Integration token required")
    auth_rate(request, f"integration:{digest(raw)}")
    scope(conn, workspace_id)
    row = query(conn, """
        SELECT id,dataset_id,label,expires_at,revoked_at FROM integration_keys
        WHERE workspace_id=:ws AND digest=:digest AND expires_at>now() AND revoked_at IS NULL
    """, ws=workspace_id, digest=digest(raw)).mappings().one_or_none()
    if row is None:
        raise HTTPException(401, "Invalid or expired integration token")
    return KeyView(**row)


Key = Annotated[KeyView, Depends(key_access)]


def record_event(conn, ws, key, action):
    query(conn, """
        INSERT INTO integration_events(workspace_id,key_id,action) VALUES (:ws,:key,:action)
    """, ws=ws, key=key.id, action=action)


@router.get("/access/dataset")
def read_dataset(workspace_id: UUID, conn: DB, key: Key) -> DatasetView:
    result = dataset(conn, workspace_id, key.dataset_id)
    record_event(conn, workspace_id, key, "dataset.read")
    return result


@router.get("/access/reports/{report_id}")
def read_report(workspace_id: UUID, report_id: UUID, conn: DB, key: Key) -> Report:
    result = report_by_id(conn, workspace_id, report_id)
    if result.dataset_id != key.dataset_id:
        raise HTTPException(404, "Report not found")
    record_event(conn, workspace_id, key, "report.read")
    return result
