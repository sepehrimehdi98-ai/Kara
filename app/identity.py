import hashlib
import logging
import secrets
import smtplib
import time
from typing import Annotated, Literal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Request, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.engine import Connection

from app.database import connection, query, scope
from app.email_delivery import Purpose, delivery_configured, send_identity_code

router = APIRouter(prefix="/api/v1", tags=["Identity"])
DB = Annotated[Connection, Depends(connection, scope="function")]
Role = Literal["owner", "administrator", "analyst", "viewer"]
hasher = PasswordHasher()
missing_password_hash = hasher.hash(secrets.token_urlsafe(32))
logger = logging.getLogger("app.identity")


class Email(BaseModel):
    email: str = Field(max_length=254, pattern=r"^[^\s@,<>\x00]+@[^\s@,<>\x00]+\.[^\s@,<>\x00]+$")

    @field_validator("email")
    @classmethod
    def normalize(cls, value: str) -> str:
        return value.casefold()


class Credentials(Email):
    password: str = Field(min_length=12, max_length=128)


class Token(BaseModel):
    token: str = Field(min_length=1, max_length=128)


class Registration(BaseModel):
    token: str | None = None
    verification_required: bool = False


class PasswordReset(Token):
    password: str = Field(min_length=12, max_length=128)


class WorkspaceInput(BaseModel):
    name: str = Field(min_length=1, max_length=120, pattern=r"\S")
    currency: str = Field(default="USD", pattern=r"^[A-Z]{3}$")
    timezone: str = "UTC"

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value):
        try:
            ZoneInfo(value)
        except (ValueError, ZoneInfoNotFoundError) as exc:
            raise ValueError("Use an IANA timezone") from exc
        return value


class WorkspaceView(WorkspaceInput):
    id: UUID
    role: Role


class Invitation(Email):
    role: Literal["administrator", "analyst", "viewer"]


class AuditEvent(BaseModel):
    id: int
    actor_id: UUID
    action: str
    occurred_at: str


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def auth_rate(request: Request, key: str) -> None:
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(503, "Database unavailable")
    ip = request.client.host if request.client else "unknown"
    window = int(time.time()) // 60
    with engine.begin() as conn:
        counts = [
            query(conn, """
                INSERT INTO auth_attempts VALUES (:bucket, :window, 1)
                ON CONFLICT (bucket, window_id) DO UPDATE SET count = auth_attempts.count + 1
                RETURNING count
            """, bucket=digest(bucket), window=window).scalar_one()
            for bucket in sorted({f"ip:{ip}", f"account:{key}"})
        ]
        if secrets.randbelow(128) == 0:
            query(conn, "DELETE FROM auth_attempts WHERE window_id < :window", window=window - 2)
    if max(counts) > 10:
        raise HTTPException(429, "Too many authentication attempts", headers={"Retry-After": "60"})


session_security = HTTPBearer(auto_error=False, scheme_name="SessionBearer")


def bearer(auth: Annotated[HTTPAuthorizationCredentials | None, Security(session_security)]) -> str:
    if auth is None or not 1 <= len(auth.credentials) <= 128:
        raise HTTPException(401, "Authentication required", headers={"WWW-Authenticate": "Bearer"})
    return digest(auth.credentials)


def actor(request: Request, conn: DB, session: Annotated[str, Depends(bearer)]) -> UUID:
    user = query(conn, """
        SELECT sessions.user_id FROM sessions JOIN users ON users.id=sessions.user_id
        WHERE sessions.digest=:digest AND sessions.expires_at > now()
            AND (NOT :required OR users.email_verified_at IS NOT NULL)
    """, digest=session, required=request.app.state.settings.require_verified_email).scalar_one_or_none()
    if user is None:
        raise HTTPException(401, "Invalid or expired session")
    query(conn, "SELECT set_config('app.user_id', :value, true)", value=str(user))
    return user


Actor = Annotated[UUID, Depends(actor)]


def membership(conn, workspace_id, user, roles: set[str] | None = None):
    scope(conn, workspace_id)
    role = query(conn, """
        SELECT role FROM memberships WHERE workspace_id=:workspace_id AND user_id=:user
    """, workspace_id=workspace_id, user=user).scalar_one_or_none()
    if role is None:
        raise HTTPException(404, "Workspace not found")
    if roles is not None and role not in roles:
        raise HTTPException(403, "Insufficient permission")
    return role


def audit(conn, workspace_id, user, action):
    query(conn, """
        INSERT INTO audit_events (workspace_id, actor_id, action)
        VALUES (:workspace_id, :user, :action)
    """, workspace_id=workspace_id, user=user, action=action)


def session_for(conn, user):
    raw = secrets.token_urlsafe(32)
    query(conn, """
        INSERT INTO sessions VALUES (:digest, :user, now() + interval '12 hours')
    """, digest=digest(raw), user=user)
    return Token(token=raw)


@router.post("/auth/register", status_code=201, response_model_exclude_none=True)
def register(data: Credentials, request: Request, conn: DB) -> Registration:
    auth_rate(request, data.email)
    user = query(conn, """
        INSERT INTO users (email, password_hash) VALUES (:email, :password)
        ON CONFLICT (email) DO NOTHING RETURNING id
    """, email=data.email, password=hasher.hash(data.password)).scalar_one_or_none()
    if user is None:
        raise HTTPException(409, "Account already exists")
    if request.app.state.settings.require_verified_email:
        return Registration(verification_required=True)
    return Registration(token=session_for(conn, user).token)


@router.post("/auth/login")
def login(data: Credentials, request: Request, conn: DB) -> Token:
    auth_rate(request, data.email)
    row = query(conn, """
        SELECT id, password_hash, email_verified_at FROM users WHERE email=:email FOR SHARE
    """, email=data.email).one_or_none()
    try:
        hasher.verify(row.password_hash if row else missing_password_hash, data.password)
    except VerifyMismatchError:
        raise HTTPException(401, "Invalid credentials") from None
    if row is None:
        raise HTTPException(401, "Invalid credentials")
    if request.app.state.settings.require_verified_email and row.email_verified_at is None:
        raise HTTPException(403, "Email verification required")
    return session_for(conn, row.id)


@router.delete("/auth/session", status_code=204)
def logout(conn: DB, session: Annotated[str, Depends(bearer)]):
    query(conn, "DELETE FROM sessions WHERE digest=:digest", digest=session)


def issue_identity_code(data: Email, request: Request, purpose: Purpose):
    auth_rate(request, data.email)
    settings = request.app.state.settings
    if not delivery_configured(settings):
        raise HTTPException(503, "Identity email delivery unavailable")
    raw = secrets.token_urlsafe(32)
    token_digest = digest(raw)
    table = "email_verification_tokens" if purpose == "verify_email" else "recovery_tokens"
    with request.app.state.engine.begin() as conn:
        user = query(conn, """
            SELECT id FROM users WHERE email=:email
                AND (NOT :verify OR email_verified_at IS NULL)
            FOR UPDATE
        """, email=data.email, verify=purpose == "verify_email").scalar_one_or_none()
        if user is not None:
            query(conn, f"DELETE FROM {table} WHERE user_id=:user", user=user)
            query(conn, f"""
                INSERT INTO {table} VALUES (:digest, :user, now() + interval '20 minutes')
            """, digest=token_digest, user=user)
    if user is not None:
        try:
            send_identity_code(settings, purpose, data.email, raw)
        except (httpx.HTTPError, OSError, smtplib.SMTPException, ValueError):
            logger.warning("identity email delivery failed purpose=%s", purpose)
            with request.app.state.engine.begin() as conn:
                query(conn, f"DELETE FROM {table} WHERE digest=:digest", digest=token_digest)
    return {"status": "accepted"}


@router.post("/auth/recovery", status_code=202)
def recovery(data: Email, request: Request):
    return issue_identity_code(data, request, "reset_password")


@router.post("/auth/email-verification/request", status_code=202)
def request_verification(data: Email, request: Request):
    return issue_identity_code(data, request, "verify_email")


@router.post("/auth/email-verification/confirm", status_code=204)
def confirm_verification(data: Token, request: Request, conn: DB):
    auth_rate(request, f"verify-email:{digest(data.token)}")
    token = digest(data.token)
    user = query(conn, """
        SELECT user_id FROM email_verification_tokens WHERE digest=:digest AND expires_at > now()
    """, digest=token).scalar_one_or_none()
    if user is not None:
        query(conn, "SELECT id FROM users WHERE id=:user FOR UPDATE", user=user)
        used = query(conn, """
            DELETE FROM email_verification_tokens
            WHERE digest=:digest AND expires_at > now() RETURNING user_id
        """, digest=token).scalar_one_or_none()
        if used is not None:
            query(conn, "UPDATE users SET email_verified_at=now() WHERE id=:user", user=user)
            query(conn, "DELETE FROM sessions WHERE user_id=:user", user=user)
            return
    raise HTTPException(400, "Invalid or expired verification code")


@router.post("/auth/reset", status_code=204)
def reset(data: PasswordReset, request: Request, conn: DB):
    auth_rate(request, "password-reset")
    token = digest(data.token)
    user = query(conn, """
        SELECT user_id FROM recovery_tokens WHERE digest=:digest AND expires_at > now()
    """, digest=token).scalar_one_or_none()
    if user is not None:
        query(conn, "SELECT id FROM users WHERE id=:user FOR UPDATE", user=user)
        used = query(conn, """
            DELETE FROM recovery_tokens WHERE digest=:digest AND expires_at > now() RETURNING user_id
        """, digest=token).scalar_one_or_none()
        if used is not None:
            query(conn, "UPDATE users SET password_hash=:password WHERE id=:user",
                  password=hasher.hash(data.password), user=user)
            query(conn, "DELETE FROM sessions WHERE user_id=:user", user=user)
            return
    raise HTTPException(400, "Invalid or expired recovery token")


@router.post("/workspaces", status_code=201)
def create_workspace(data: WorkspaceInput, conn: DB, user: Actor) -> WorkspaceView:
    workspace_id = uuid4()
    scope(conn, workspace_id)
    query(conn, "INSERT INTO workspaces (id,name,currency,timezone) VALUES (:id,:name,:currency,:timezone)",
          id=workspace_id, **data.model_dump())
    query(conn, "INSERT INTO memberships VALUES (:id,:user,'owner')", id=workspace_id, user=user)
    audit(conn, workspace_id, user, "workspace.created")
    return WorkspaceView(id=workspace_id, role="owner", **data.model_dump())


@router.get("/workspaces")
def list_workspaces(conn: DB, user: Actor) -> list[WorkspaceView]:
    memberships = query(conn, """
        SELECT workspace_id, role FROM memberships WHERE user_id=:user ORDER BY workspace_id
    """, user=user).all()
    result = []
    for row in memberships:
        scope(conn, row.workspace_id)
        workspace = query(conn, "SELECT id,name,currency,timezone FROM workspaces WHERE id=:id",
                          id=row.workspace_id).mappings().one()
        result.append(WorkspaceView(role=row.role, **workspace))
    return result


@router.post("/workspaces/{workspace_id}/invitations", status_code=201)
def invite(workspace_id: UUID, data: Invitation, conn: DB, user: Actor) -> Token:
    role = membership(conn, workspace_id, user, {"owner", "administrator"})
    if role != "owner" and data.role == "administrator":
        raise HTTPException(403, "Only owners can invite administrators")
    raw = secrets.token_urlsafe(32)
    query(conn, """
        INSERT INTO invitations (workspace_id,digest,email,role,expires_at)
        VALUES (:id,:digest,:email,:role,now()+interval '72 hours')
    """, id=workspace_id, digest=digest(raw), **data.model_dump())
    audit(conn, workspace_id, user, "invitation.created")
    return Token(token=raw)


@router.post("/workspaces/{workspace_id}/invitations/accept", status_code=204)
def accept(workspace_id: UUID, data: Token, conn: DB, user: Actor):
    scope(conn, workspace_id)
    role = query(conn, """
        UPDATE invitations SET accepted_at=now()
        WHERE workspace_id=:id AND digest=:digest AND expires_at > now()
            AND accepted_at IS NULL AND email=(SELECT email FROM users WHERE id=:user)
        RETURNING role
    """, id=workspace_id, digest=digest(data.token), user=user).scalar_one_or_none()
    if role is None:
        raise HTTPException(404, "Invitation not found")
    query(conn, "INSERT INTO memberships VALUES (:id,:user,:role) ON CONFLICT DO NOTHING",
          id=workspace_id, user=user, role=role)
    audit(conn, workspace_id, user, "invitation.accepted")


@router.get("/workspaces/{workspace_id}/audit")
def audit_log(workspace_id: UUID, conn: DB, user: Actor) -> list[AuditEvent]:
    membership(conn, workspace_id, user, {"owner", "administrator"})
    return [AuditEvent(id=row.id, actor_id=row.actor_id, action=row.action,
                       occurred_at=row.occurred_at.isoformat())
            for row in query(conn, """
                SELECT id,actor_id,action,occurred_at FROM audit_events
                WHERE workspace_id=:id ORDER BY id DESC LIMIT 100
            """, id=workspace_id)]


class Member(BaseModel):
    user_id: UUID
    email: str
    role: Role


@router.get("/workspaces/{workspace_id}/members")
def list_members(workspace_id: UUID, conn: DB, user: Actor) -> list[Member]:
    membership(conn, workspace_id, user, {"owner", "administrator"})
    return [Member(**row) for row in query(conn, """
        SELECT m.user_id, u.email, m.role FROM memberships m JOIN users u ON u.id=m.user_id
        WHERE m.workspace_id=:id ORDER BY m.user_id LIMIT 100
    """, id=workspace_id).mappings()]


@router.delete("/workspaces/{workspace_id}/members/{member_id}", status_code=204)
def remove_member(workspace_id: UUID, member_id: UUID, conn: DB, user: Actor):
    membership(conn, workspace_id, user, {"owner"})
    removed = query(conn, """
        DELETE FROM memberships WHERE workspace_id=:id AND user_id=:member
          AND role <> 'owner' RETURNING user_id
    """, id=workspace_id, member=member_id).scalar_one_or_none()
    if removed is None:
        raise HTTPException(404, "Removable member not found")
    audit(conn, workspace_id, user, "membership.removed")


@router.get("/workspaces/{workspace_id}")
def get_workspace(workspace_id: UUID, conn: DB, user: Actor) -> WorkspaceView:
    role = membership(conn, workspace_id, user)
    row = query(conn, """
        SELECT id,name,currency,timezone FROM workspaces WHERE id=:id
    """, id=workspace_id).mappings().one()
    return WorkspaceView(role=role, **row)
