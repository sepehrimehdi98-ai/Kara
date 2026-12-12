import calendar
from datetime import date
from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from app.analytics import Evidence, evidence, source_rows
from app.data_studio import dataset
from app.database import query
from app.identity import DB, Actor, audit, membership
from app.patterns import describe

router = APIRouter(
    prefix="/api/v1/workspaces/{workspace_id}", tags=["Verified analysis"]
)
admins = {"owner", "administrator"}
base = "/datasets/{dataset_id}"


class Mapping(BaseModel):
    model_config = ConfigDict(extra="forbid")
    day: str
    measure: str
    unit: str = Field(pattern=r"^[A-Z]{3}$|^count$")
    related: str | None = None
    entity: str | None = None
    series: str | None = Field(default=None, max_length=120, pattern=r"[^\s]")


class Approval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=0)
    mapping: Mapping | None


class Profile(Approval):
    suggestions: dict[str, list[str]]


class Window(BaseModel):
    start: date
    end: date
    version: int = Field(gt=0)


class Result(BaseModel):
    version: int
    unit: str
    records: list[Evidence]
    statistics: dict[str, Decimal | bool | str | list[str] | dict[str, Decimal] | None]


def current(conn, ws, ds):
    row = (
        query(
            conn,
            """
        SELECT version,mapping FROM analysis_profiles
        WHERE workspace_id=:ws AND dataset_id=:ds ORDER BY version DESC LIMIT 1
    """,
            ws=ws,
            ds=ds.id,
        )
        .mappings()
        .first()
    )
    hints = {
        key: [
            f.key for f in ds.fields if f.type in types and (key != "day" or f.required)
        ]
        for key, types in {
            "day": {"date"},
            "measure": {"currency", "numeric"},
            "entity": {"text", "category"},
        }.items()
    }
    return Profile(**(row or {"version": 0, "mapping": None}), suggestions=hints)


@router.get(base + "/profile")
def profile(workspace_id: UUID, dataset_id: UUID, conn: DB, user: Actor) -> Profile:
    membership(conn, workspace_id, user)
    return current(conn, workspace_id, dataset(conn, workspace_id, dataset_id))


@router.put(base + "/profile")
def approve(
    workspace_id: UUID, dataset_id: UUID, data: Approval, conn: DB, user: Actor
) -> Profile:
    membership(conn, workspace_id, user, admins)
    ds = dataset(conn, workspace_id, dataset_id)
    state = current(conn, workspace_id, ds)
    m = data.mapping
    fields = {f.key: f.type for f in ds.fields}
    if m:
        blocked = {"open_amount", "opening_balance", "balance", "stock"}
        if (
            m.day not in state.suggestions["day"]
            or m.measure not in state.suggestions["measure"]
            or m.related is not None
            and (
                m.related not in state.suggestions["measure"] or m.related == m.measure
            )
            or m.entity is not None
            and m.entity not in state.suggestions["entity"]
            or ("currency" in fields and m.unit == "count")
            or (fields.get(m.measure) == "currency" and m.unit == "count")
            or ("kind" in fields or "metric" in fields) != bool(m.series)
            or "kind" in fields
            and "metric" in fields
            or m.measure in blocked
            or m.related in blocked
            or m.series == "opening_balance"
            or m.series
            and chr(0) in m.series
            or m.series
            and any(
                f.key in {"kind", "metric"}
                and f.categories
                and m.series not in f.categories
                for f in ds.fields
            )
        ):
            raise HTTPException(
                422, "Choose compatible additive fields and a single series"
            )
    if data.version != state.version:
        raise HTTPException(409, "Reload the latest mapping before approving")
    saved = query(
        conn,
        """
        INSERT INTO analysis_profiles(workspace_id,dataset_id,version,approved_by,mapping)
        VALUES (:ws,:ds,:v,:actor,CAST(:mapping AS jsonb))
        ON CONFLICT DO NOTHING RETURNING version
    """,
        ws=workspace_id,
        ds=dataset_id,
        v=state.version + 1,
        actor=user,
        mapping=m.model_dump_json() if m else None,
    ).scalar()
    if saved is None:
        raise HTTPException(409, "Reload the latest mapping before approving")
    audit(conn, workspace_id, user, "profile.approved" if m else "profile.revoked")
    return current(conn, workspace_id, ds)


def months_for(period):
    a, b = period.start, period.end
    n = (b.year - a.year) * 12 + b.month - a.month + 1
    if (
        a.day != 1
        or b.day != calendar.monthrange(b.year, b.month)[1]
        or not 1 <= n <= 120
    ):
        raise HTTPException(422, "Select 1–120 complete calendar months")
    return [
        f"{a.year + (a.month - 1 + i) // 12:04d}-{(a.month - 1 + i) % 12 + 1:02d}"
        for i in range(n)
    ]


@router.post(base + "/patterns")
def patterns(
    workspace_id: UUID, dataset_id: UUID, period: Window, conn: DB, user: Actor
) -> Result:
    state = profile(workspace_id, dataset_id, conn, user)
    m = state.mapping
    if m is None or state.version != period.version:
        raise HTTPException(409, "A current approved mapping is required")
    months = months_for(period)
    rows = source_rows(conn, workspace_id, dataset_id, m.day, period.start, period.end)
    selected = []
    for row in rows:
        d = row.data
        if "basis" in d and d["basis"] != "actual":
            continue
        if m.series and d.get("kind", d.get("metric")) != m.series:
            continue
        if (
            "currency" in d
            and d["currency"] != m.unit
            or any(
                d.get(k) in (None, "") for k in (m.measure, m.related, m.entity) if k
            )
        ):
            raise HTTPException(422, "Contradictory unit or missing approved value")
        selected.append(row)
    stats = describe(selected, m, months)
    audit(conn, workspace_id, user, "patterns." + stats["status"])
    return Result(
        version=state.version,
        unit=m.unit,
        records=[evidence(r) for r in selected],
        statistics=stats,
    )


@router.get("/operations")
def operations(
    workspace_id: UUID, request: Request, conn: DB, user: Actor
) -> dict[str, int | bool]:
    membership(conn, workspace_id, user, admins)
    counts = (
        query(
            conn,
            """
        SELECT count(*) FILTER(WHERE action='patterns.insufficient') AS insufficient,
               count(*) FILTER(WHERE action='patterns.supported') AS supported,
               count(*) FILTER(WHERE action='rag.ai.requested') AS external_requests,
               count(*) FILTER(WHERE action='chat.clarification') AS clarifications
        FROM audit_events WHERE workspace_id=:ws
    """,
            ws=workspace_id,
        )
        .mappings()
        .one()
    )
    settings = request.app.state.settings
    return dict(counts) | {
        "provider_enabled": bool(
            settings.openrouter_rag_enabled and settings.openrouter_api_key
        )
    }
