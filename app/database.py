from collections.abc import Iterator
from uuid import UUID

from fastapi import HTTPException, Request
from pydantic import SecretStr
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine, make_url


def postgres_url(secret: SecretStr | None):
    if secret is None:
        raise ValueError("A PostgreSQL URL is required")
    url = make_url(secret.get_secret_value())
    if url.drivername not in {"postgres", "postgresql", "postgresql+psycopg"}:
        raise ValueError("Use a PostgreSQL connection URL")
    return url.set(drivername="postgresql+psycopg")


def make_engine(secret: SecretStr) -> Engine:
    return create_engine(
        postgres_url(secret), pool_pre_ping=True, pool_size=5, max_overflow=5,
        pool_timeout=5, pool_recycle=900, pool_use_lifo=True, connect_args={"connect_timeout": 5}, hide_parameters=True,
    )


def connection(request: Request) -> Iterator[Connection]:
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(503, "Database unavailable")
    with engine.begin() as conn:
        if request.app.state.settings.environment == "production" and not isolated_runtime(conn):
            raise HTTPException(503, "Workspace isolation unavailable")
        yield conn


def query(conn: Connection, sql: str, **params):
    return conn.execute(text(sql), params)


def scope(conn: Connection, workspace_id: UUID):
    query(conn, "SELECT set_config('app.workspace_id', :value, true)", value=str(workspace_id))


def isolated_runtime(conn):
    """Fail closed if the runtime can bypass tenant policies or protected tables drift."""
    return query(conn, """
        WITH protected AS (
            SELECT unnest(ARRAY['workspaces','memberships','datasets','records','record_revisions',
                'analysis_profiles','analyst_conversations','rag_policies','reports','issues',
                'audit_events','invitations','integration_keys','integration_events']) AS name
        )
        SELECT bool_and(t.oid IS NOT NULL AND t.relrowsecurity AND t.relforcerowsecurity
                AND NOT pg_has_role(t.relowner,'MEMBER')
                AND NOT r.rolsuper AND NOT r.rolbypassrls)
        FROM protected p LEFT JOIN pg_class t ON t.oid=to_regclass(p.name)
        CROSS JOIN pg_roles r WHERE r.rolname=current_user
    """).scalar_one()
