import hashlib
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.analytics import Evidence, FinancialInput, calculate_financial
from app.database import query
from app.identity import DB, Actor, audit, membership

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/issues", tags=["Intelligence"])
Status = Literal["open", "acknowledged", "investigating", "resolved"]
operators = {"owner", "administrator", "analyst"}


class DetectionInput(FinancialInput):
    revenue_decline: Decimal = Field(default=Decimal("0.10"), gt=0, le=1)
    margin_compression: Decimal = Field(default=Decimal("0.05"), gt=0, le=1)
    revenue_concentration: Decimal = Field(default=Decimal("0.40"), gt=0, le=1)


class Finding(BaseModel):
    code: str
    title: str
    description: str
    severity: Literal["medium", "high"]
    start: date
    end: date
    currency: str
    supporting_metrics: dict[str, Decimal]
    evidence: list[Evidence]
    recommended_action: str
    method: Literal["deterministic_threshold"] = "deterministic_threshold"


class Issue(BaseModel):
    id: UUID
    dataset_id: UUID
    finding: Finding
    status: Status
    created_at: datetime
    updated_at: datetime


class StatusUpdate(BaseModel):
    status: Status


def detect(req, result):
    actual, prior = result.actual, result.prior_actual

    def finding(code, title, description, severity, metrics, action, refs):
        return Finding(code=code, title=title, description=description, severity=severity,
                       start=req.start, end=req.end, currency=req.currency, supporting_metrics=metrics,
                       recommended_action=action, evidence=refs)

    if actual.cash_flow < 0:
        yield finding("negative_cash_flow", "Negative cash flow",
                      "Recorded cash outflows exceed cash inflows.", "high",
                      {"cash_flow": actual.cash_flow}, "Reconcile cash movements and review payment timing.",
                      actual.evidence)
    if result.revenue_growth is not None and result.revenue_growth <= -req.revenue_decline:
        yield finding("revenue_decline", "Revenue declined",
                      "Revenue declined by at least the configured threshold.", "high",
                      {"current": actual.revenue, "prior": prior.revenue, "growth": result.revenue_growth},
                      "Review changes in sales volume, pricing, and revenue timing.",
                      actual.evidence + prior.evidence)
    if prior and prior.net_margin is not None and actual.net_margin is not None:
        change = actual.net_margin - prior.net_margin
        if change <= -req.margin_compression:
            yield finding("margin_compression", "Net margin compressed",
                          "Net margin fell by at least the configured threshold.", "medium",
                          {"current_margin": actual.net_margin, "prior_margin": prior.net_margin},
                          "Compare cost and revenue mix between the two periods.", actual.evidence + prior.evidence)
    if actual.revenue_concentration is not None and actual.revenue_concentration >= req.revenue_concentration:
        yield finding("revenue_concentration", "Revenue concentration",
                      "The top customer share meets the configured threshold.", "medium",
                      {"top_customer_share": actual.revenue_concentration},
                      "Review customer retention and exposure to a loss of revenue.", actual.evidence)
    if result.budget_profit_variance is not None and result.budget_profit_variance < 0:
        yield finding("negative_budget_variance", "Profit below budget",
                      "Actual net profit is below budgeted net profit.", "medium",
                      {"actual_profit": actual.net_profit, "budget_profit": result.budget.net_profit},
                      "Reconcile budget assumptions and compare category-level variances.",
                      actual.evidence + result.budget.evidence)


def persist_finding(conn, workspace_id, dataset_id, user, finding):
    payload = finding.model_dump_json()
    key = hashlib.sha256(f"{dataset_id}:{payload}".encode()).hexdigest()
    row = query(conn, """
        INSERT INTO issues(workspace_id,dataset_id,fingerprint,finding)
        VALUES (:ws,:ds,:fingerprint,CAST(:finding AS jsonb))
        ON CONFLICT DO NOTHING
        RETURNING id,dataset_id,finding,status,created_at,updated_at
    """, ws=workspace_id, ds=dataset_id, fingerprint=key, finding=payload).mappings().one_or_none()
    if row is None:
        row = query(conn, """
            SELECT id,dataset_id,finding,status,created_at,updated_at FROM issues
            WHERE workspace_id=:ws AND fingerprint=:fingerprint
        """, ws=workspace_id, fingerprint=key).mappings().one()
    else:
        audit(conn, workspace_id, user, "issue.detected")
    return Issue(**row)


@router.post("/detect")
def detect_issues(workspace_id: UUID, req: DetectionInput, conn: DB, user: Actor) -> list[Issue]:
    membership(conn, workspace_id, user, operators)
    return [
        persist_finding(conn, workspace_id, req.dataset_id, user, finding)
        for finding in detect(req, calculate_financial(conn, workspace_id, req))
    ]


@router.get("")
def list_issues(workspace_id: UUID, conn: DB, user: Actor,
                offset: Annotated[int, Query(ge=0)] = 0,
                limit: Annotated[int, Query(ge=1, le=100)] = 50) -> list[Issue]:
    membership(conn, workspace_id, user)
    return [Issue(**row) for row in query(conn, """
        SELECT id,dataset_id,finding,status,created_at,updated_at FROM issues
        WHERE workspace_id=:ws ORDER BY created_at DESC,id OFFSET :offset LIMIT :limit
    """, ws=workspace_id, offset=offset, limit=limit).mappings()]


@router.patch("/{issue_id}")
def update_issue(workspace_id: UUID, issue_id: UUID, req: StatusUpdate, conn: DB, user: Actor) -> Issue:
    membership(conn, workspace_id, user, operators)
    row = query(conn, """
        UPDATE issues SET status=:status,updated_at=now() WHERE workspace_id=:ws AND id=:id
        RETURNING id,dataset_id,finding,status,created_at,updated_at
    """, ws=workspace_id, id=issue_id, status=req.status).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Issue not found")
    audit(conn, workspace_id, user, "issue." + req.status)
    return Issue(**row)
