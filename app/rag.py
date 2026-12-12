import json
from collections import defaultdict
from datetime import date
from decimal import Decimal, localcontext
from typing import Literal
from uuid import UUID

import httpx
from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.ai import free_completion
from app.analytics import Evidence, evidence, require_field, source_rows
from app.data_studio import dataset
from app.identity import DB, Actor, audit, auth_rate, membership
from app.intelligence import Finding, Issue, operators, persist_finding
from app.rag_policies import Domain, PolicyReference, Topic, retrieve_policies, router

ActionCode = Literal["verify_invoice", "review_disputes", "review_payment_schedule", "review_cash_reserve"]
Hypothesis = Literal["collection_delay", "payment_timing"]


class AnalysisRequest(BaseModel):
    dataset_id: UUID
    domain: Domain
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    as_of: date
    forecast_end: date | None = None
    threshold: Decimal = Field(default=Decimal(0), ge=0, max_digits=28, decimal_places=8)
    search: str = Field(default="", max_length=200)
    request_ai: bool = False

    @model_validator(mode="after")
    def validate_period(self):
        if self.domain == "receivables" and self.forecast_end is not None:
            raise ValueError("Receivables use a snapshot date")
        if self.domain == "liquidity" and (
            self.forecast_end is None or not 1 <= (self.forecast_end - self.as_of).days <= 90
        ):
            raise ValueError("Provide a liquidity forecast from 1 to 90 days after the snapshot")
        if chr(0) in self.search:
            raise ValueError("Search contains an unsupported character")
        self.search = self.search.strip()
        return self


class CorrectiveAction(BaseModel):
    code: ActionCode
    instruction: str
    suggested_owner: str
    follow_up: str
    success_metric: str
    source: Literal["rule", "ai"]
    policy_ids: list[UUID]


class AnalysisResult(BaseModel):
    domain: Domain
    dataset_id: UUID
    as_of: date
    forecast_end: date | None
    currency: str
    data_status: Literal["available", "insufficient"]
    metrics: dict[str, Decimal] = Field(default_factory=dict)
    evidence: list[Evidence] = Field(default_factory=list)
    policies: list[PolicyReference]
    issue: Issue | None = None
    action: CorrectiveAction | None = None
    ai_status: Literal["not_requested", "disabled", "unavailable", "available"] = "not_requested"
    model: str | None = None
    ai_hypothesis: Hypothesis | None = None
    ai_status_reason: Literal["no_supported_signal"] | None = None


class ModelSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: ActionCode
    evidence_ids: list[str] = Field(min_length=1, max_length=6)
    hypothesis: Hypothesis | None


receivable_fields = {
    "snapshot_date": {"date"},
    "invoice_id": {"text"},
    "due_date": {"date"},
    "open_amount": {"currency"},
    "currency": {"text", "category"},
}
liquidity_fields = {
    "date": {"date"},
    "kind": {"text", "category"},
    "amount": {"currency"},
    "currency": {"text", "category"},
}

actions = {
    "collections": ("verify_invoice", "Confirm delivery and prioritize overdue invoices for review.",
                    "Accounts receivable", "During the next collections review", "Overdue open amount"),
    "invoice_dispute": ("review_disputes", "Check whether overdue invoices have unresolved disputes.",
                        "Accounts receivable", "During the next collections review", "Unresolved disputes"),
    "payment_schedule": ("review_payment_schedule", "Review the timing and priority of planned payments.",
                         "Treasury", "Before the next planned cash outflow", "Minimum projected cash"),
    "cash_reserve": ("review_cash_reserve", "Validate the opening balance and available cash reserves.",
                     "Treasury", "Before the next planned cash outflow", "Minimum projected cash"),
}


def read_source(conn, ws, req):
    fields = {field.key: field.type for field in dataset(conn, ws, req.dataset_id).fields}
    receivables = req.domain == "receivables"
    for field, types in (receivable_fields if receivables else liquidity_fields).items():
        require_field(fields, field, types)
    rows = source_rows(conn, ws, req.dataset_id, "snapshot_date" if receivables else "date",
                       req.as_of, req.forecast_end or req.as_of)
    if any(row.data["currency"] != req.currency for row in rows):
        raise HTTPException(422, "Domain data must match the requested currency")
    return rows


def receivables_metrics(req, rows):
    open_total = overdue = Decimal(0)
    overdue_refs = []
    invoice_ids = set()
    for row in rows:
        invoice, due, value = (row.data[key] for key in ("invoice_id", "due_date", "open_amount"))
        if not invoice or invoice in invoice_ids or due is None or value is None or Decimal(value) < 0:
            raise HTTPException(422, "Each snapshot needs unique invoices, due dates and nonnegative balances")
        invoice_ids.add(invoice)
        amount = Decimal(value)
        open_total += amount
        if amount > 0 and date.fromisoformat(due) < req.as_of:
            overdue += amount
            overdue_refs.append(evidence(row))
    metrics = {"open_amount": open_total, "overdue_amount": overdue, "overdue_count": Decimal(len(overdue_refs))}
    finding = None
    if overdue > req.threshold:
        finding = Finding(
            code="overdue_receivables", title="Overdue receivables exceed threshold",
            description="Open invoices past their due date exceed the reported threshold.",
            severity="medium", start=req.as_of, end=req.as_of, currency=req.currency,
            supporting_metrics={"overdue_amount": overdue, "threshold": req.threshold},
            evidence=overdue_refs, recommended_action=actions["collections"][1],
        )
    return metrics, finding


def cash_projection(req, rows):
    opening = []
    future = defaultdict(Decimal)
    for row in rows:
        day, kind, value = (row.data[key] for key in ("date", "kind", "amount"))
        if value is None:
            raise HTTPException(422, "Liquidity entries require amounts")
        amount = Decimal(value)
        if kind == "opening_balance" and date.fromisoformat(day) == req.as_of:
            opening.append(amount)
        elif kind in {"cash_in", "cash_out"} and date.fromisoformat(day) > req.as_of and amount >= 0:
            future[day] += amount if kind == "cash_in" else -amount
        else:
            raise HTTPException(422, "Use an opening balance on the snapshot date and future cash movements")
    if len(opening) > 1:
        raise HTTPException(422, "Use one opening balance for the forecast")
    if not opening:
        return {}, None
    balance = minimum = opening[0]
    first_low = req.as_of.isoformat()
    for day in sorted(future):
        balance += future[day]
        if balance < minimum:
            minimum, first_low = balance, day
    metrics = {"opening_balance": opening[0], "projected_end_balance": balance, "minimum_projected_cash": minimum}
    return metrics, first_low


def liquidity_metrics(req, rows):
    metrics, first_low = cash_projection(req, rows)
    if not metrics:
        return {}, None, None
    minimum = metrics["minimum_projected_cash"]
    finding = None
    if minimum < req.threshold:
        finding = Finding(
            code="projected_cash_below_floor", title="Projected cash below reserve threshold",
            description="The forecast falls below the selected reserve, given the supplied planned cash movements.",
            severity="high", start=req.as_of, end=req.forecast_end, currency=req.currency,
            supporting_metrics={"minimum_projected_cash": minimum, "threshold": req.threshold},
            evidence=[evidence(row) for row in rows], recommended_action=actions["payment_schedule"][1],
        )
    return metrics, finding, first_low


def corrective_action(topic: Topic, policies: list[PolicyReference], source) -> CorrectiveAction:
    code, instruction, owner, follow_up, metric = actions[topic]
    return CorrectiveAction(code=code, instruction=instruction, suggested_owner=owner,
                            follow_up=follow_up, success_metric=metric, source=source,
                            policy_ids=[policy.id for policy in policies if policy.topic == topic])


def apply_model(client, key, result, default_topic, signal):
    # Only controlled labels enter the provider payload. References map back locally.
    policy_labels = {f"P{i}": policy.topic for i, policy in enumerate(result.policies, 1)}
    action_topics = {actions[topic][0]: topic for topic in {default_topic, *policy_labels.values()}}
    expected = "collection_delay" if result.domain == "receivables" else "payment_timing"

    def valid(output):
        topic = action_topics.get(output.code)
        supporting = set(output.evidence_ids)
        policy_refs = supporting - {"F1"}
        matching = {ref for ref, label in policy_labels.items() if label == topic}
        return (len(supporting) == len(output.evidence_ids) and topic is not None and "F1" in supporting and policy_refs <= matching
                and (topic == default_topic or bool(policy_refs)) and output.hypothesis in {expected, None})

    selected = free_completion(
        client, key, ModelSelection,
        "Select a corrective action from the provided action codes. Cite F1 and only relevant "
        "policy labels. The optional hypothesis is unverified. Return the specified JSON only.",
        json.dumps({"domain": result.domain, "signal": {"F1": signal},
                    "policy_topics": policy_labels, "allowed_actions": sorted(action_topics),
                    "allowed_hypothesis": expected}),
        valid,
    )
    if selected is None:
        result.ai_status = "unavailable"
        return
    model, output = selected
    topic = action_topics[output.code]
    result.model = model
    result.ai_hypothesis = output.hypothesis
    selected_policies = [policy for index, policy in enumerate(result.policies, 1)
                         if f"P{index}" in output.evidence_ids]
    result.action = corrective_action(topic, selected_policies, "ai")
    result.ai_status = "available"


def domain_facts(conn, ws, req):
    rows = read_source(conn, ws, req)
    with localcontext(prec=40):
        if not rows:
            return rows, {}, None, None
        if req.domain == "receivables":
            metrics, finding = receivables_metrics(req, rows)
            return rows, metrics, finding, None
        metrics, finding, first_low = liquidity_metrics(req, rows)
        return rows, metrics, finding, first_low


@router.post("/analyze")
def analyze_domain(workspace_id: UUID, req: AnalysisRequest, request: Request,
                   conn: DB, user: Actor) -> AnalysisResult:
    role = membership(conn, workspace_id, user, operators)
    if req.request_ai and role != "owner":
        raise HTTPException(403, "Only workspace owners may request external AI inference")
    rows, metrics, finding, _ = domain_facts(conn, workspace_id, req)
    policies = retrieve_policies(conn, workspace_id, req.dataset_id, req.domain, req.as_of, req.search)
    result = AnalysisResult(
        domain=req.domain, dataset_id=req.dataset_id, as_of=req.as_of, forecast_end=req.forecast_end,
        currency=req.currency, data_status="available" if metrics else "insufficient",
        metrics=metrics, evidence=[evidence(row) for row in rows] if metrics else [], policies=policies,
    )
    settings = request.app.state.settings
    ai_enabled = settings.openrouter_rag_enabled and settings.openrouter_api_key is not None
    if req.request_ai and not ai_enabled:
        result.ai_status = "disabled"
    default_topic = "collections" if req.domain == "receivables" else "payment_schedule"
    signal = None
    if finding is not None:
        result.issue = persist_finding(conn, workspace_id, req.dataset_id, user, finding)
        result.action = corrective_action(default_topic, policies, "rule")
        signal = finding.code
    elif metrics and req.domain == "receivables" and metrics["overdue_amount"] > 0:
        signal = "overdue_invoices_below_alert_threshold"
    elif metrics and req.domain == "liquidity" and metrics["minimum_projected_cash"] < metrics["opening_balance"]:
        signal = "projected_balance_declines_without_reserve_breach"
    if req.request_ai and ai_enabled and signal is None:
        result.ai_status = "unavailable"
        result.ai_status_reason = "no_supported_signal"
    if req.request_ai and ai_enabled and signal is not None:
        auth_rate(request, f"rag-ai:{workspace_id}")
        audit(conn, workspace_id, user, "rag.ai.requested")
        conn.commit()  # Release the PostgreSQL transaction before contacting the optional provider.
        with httpx.Client(timeout=httpx.Timeout(6, connect=3), follow_redirects=False) as client:
            apply_model(client, settings.openrouter_api_key.get_secret_value(), result, default_topic, signal)
    return result
