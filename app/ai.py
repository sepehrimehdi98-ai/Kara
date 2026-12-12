from decimal import Decimal, InvalidOperation
from typing import Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.identity import DB, Actor, audit, auth_rate, membership

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/ai", tags=["AI Analyst"])
origin = "https://openrouter.ai/api/v1"
synthetic_evidence = {
    "sample-revenue": "Synthetic ledger revenue fell from USD 12000 to USD 10800.",
    "sample-expenses": "Synthetic expense total was unchanged at USD 7200.",
    "sample-cash": "Synthetic cash flow was USD 1100 in the latest reporting period.",
}


class AnalystInput(BaseModel):
    topic: Literal["revenue", "expenses", "cash_flow", "overview"] = "overview"


class AnalystResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    interpretation: str = Field(min_length=1, max_length=900)
    actions: list[str] = Field(min_length=1, max_length=4)
    evidence_ids: list[str] = Field(min_length=1, max_length=3)


class AnalystResult(BaseModel):
    status: Literal["available", "unavailable"]
    model: str | None = None
    analysis: AnalystResponse | None = None
    evidence: dict[str, str] = Field(default_factory=dict)


def verified_models(catalog):
    if not isinstance(catalog, dict) or not isinstance(catalog.get("data"), list):
        return []
    candidates = set()
    for entry in catalog["data"]:
        if not isinstance(entry, dict):
            continue
        model, pricing = entry.get("id"), entry.get("pricing")
        if not isinstance(model, str) or not model.endswith(":free") or model.startswith("openrouter/"):
            continue
        if not isinstance(pricing, dict) or not {"prompt", "completion"} <= pricing.keys():
            continue
        try:
            if all(isinstance(value, (str, int)) and not isinstance(value, bool)
                   and Decimal(value).is_zero() for value in pricing.values()):
                candidates.add(model)
        except InvalidOperation:
            continue
    return sorted(candidates)


def free_completion(client, key, schema, instruction, context, validate):
    """Select a currently zero-priced model and return a validated result, if available."""
    headers = {"Authorization": f"Bearer {key}"}
    try:
        catalog = client.get(origin + "/models", headers=headers).raise_for_status().json()
        models = verified_models(catalog)
    except (httpx.HTTPError, ValueError):
        return None
    for model in models[:3]:
        try:
            output = client.post(origin + "/chat/completions", headers=headers, json={
                "model": model,
                "provider": {"allow_fallbacks": False, "require_parameters": True},
                "max_tokens": 500,
                "stream": False,
                "messages": [
                    {"role": "system", "content": instruction},
                    {"role": "user", "content": context},
                ],
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {"name": "analyst", "strict": True,
                                    "schema": schema.model_json_schema()},
                },
            }).raise_for_status().json()
            if output["model"] != model:
                continue
            result = schema.model_validate_json(output["choices"][0]["message"]["content"])
            if validate(result):
                return model, result
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError, ValidationError):
            continue
    return None


def sample_analysis(client: httpx.Client, key: str, topic: str) -> AnalystResult:
    output = free_completion(
        client, key, AnalystResponse,
        "Analyze only the synthetic evidence provided. Do not invent numerical claims "
        "or assert causes. Cite evidence IDs in evidence_ids and mark explanations "
        "as hypotheses. Return only the specified JSON.",
        f"Topic: {topic}. Evidence: {synthetic_evidence}",
        lambda result: set(result.evidence_ids) <= synthetic_evidence.keys(),
    )
    if output is None:
        return AnalystResult(status="unavailable", evidence=synthetic_evidence)
    model, result = output
    return AnalystResult(status="available", model=model, analysis=result,
                         evidence={key: synthetic_evidence[key] for key in result.evidence_ids})


@router.post("/sample")
def analyze_sample(workspace_id: UUID, data: AnalystInput, req: Request, conn: DB, user: Actor) -> AnalystResult:
    membership(conn, workspace_id, user, {"owner"})
    key = req.app.state.settings.openrouter_api_key
    if key is None or not req.app.state.settings.openrouter_rag_enabled:
        return AnalystResult(status="unavailable", evidence=synthetic_evidence)
    auth_rate(req, f"sample-ai:{workspace_id}")
    audit(conn, workspace_id, user, "sample.ai.requested")
    conn.commit()
    with httpx.Client(timeout=httpx.Timeout(6, connect=3), follow_redirects=False) as client:
        return sample_analysis(client, key.get_secret_value(), data.topic)


@router.get("/status")
def ai_status(workspace_id: UUID, req: Request, conn: DB, user: Actor) -> dict[str, bool]:
    membership(conn, workspace_id, user)
    return {"configured": req.app.state.settings.openrouter_rag_enabled and req.app.state.settings.openrouter_api_key is not None}
