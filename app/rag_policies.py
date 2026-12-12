from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, model_validator

from app.data_studio import dataset
from app.database import query
from app.identity import DB, Actor, audit, membership

Domain = Literal["receivables", "liquidity"]
Topic = Literal["collections", "invoice_dispute", "payment_schedule", "cash_reserve"]
topics = {
    "receivables": {"collections", "invoice_dispute"},
    "liquidity": {"payment_schedule", "cash_reserve"},
}

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/rag", tags=["Domain Analyst"])


class PolicyInput(BaseModel):
    dataset_id: UUID
    domain: Domain
    topic: Topic
    title: str = Field(max_length=150, pattern=r"\S")
    body: str = Field(max_length=8_000, pattern=r"\S")
    effective_from: date
    effective_until: date | None = None

    @model_validator(mode="after")
    def validate_policy(self):
        if self.topic not in topics[self.domain]:
            raise ValueError("Topic must belong to the selected domain")
        if self.effective_until and self.effective_until < self.effective_from:
            raise ValueError("Policy dates are reversed")
        if chr(0) in self.title + self.body:
            raise ValueError("Policy text contains an unsupported character")
        return self


class PolicyReference(BaseModel):
    id: UUID
    topic: Topic
    title: str
    excerpt: str
    effective_from: date
    effective_until: date | None


class PolicyView(PolicyReference):
    dataset_id: UUID
    domain: Domain
    revoked_at: datetime | None
    superseded_at: datetime | None
    supersedes_id: UUID | None


class PolicyDocument(PolicyView):
    body: str


@router.get("/policies")
def list_policies(workspace_id: UUID, dataset_id: UUID, domain: Domain, conn: DB, user: Actor,
                  offset: Annotated[int, Query(ge=0)] = 0,
                  limit: Annotated[int, Query(ge=1, le=100)] = 50) -> list[PolicyView]:
    membership(conn, workspace_id, user, {"owner", "administrator"})
    dataset(conn, workspace_id, dataset_id)
    rows = query(conn, """
        SELECT id,dataset_id,domain,topic,title,left(body,1200) AS excerpt,effective_from,
            effective_until,revoked_at,superseded_at,supersedes_id
        FROM rag_policies
        WHERE workspace_id=:ws AND dataset_id=:ds AND domain=:domain
        ORDER BY created_at DESC,id OFFSET :offset LIMIT :limit
    """, ws=workspace_id, ds=dataset_id, domain=domain, offset=offset, limit=limit).mappings()
    return [PolicyView(**row) for row in rows]


def normalize_search(text: str) -> str:
    return text.translate(str.maketrans({"ك": "ک", "ي": "ی", "ى": "ی", "\u200c": " "}))


def retrieve_policies(conn, ws, dataset_id, domain, as_of, search, topic="") -> list[PolicyReference]:
    rows = query(conn, """
        WITH terms AS (SELECT plainto_tsquery('simple', :search) AS term)
        SELECT id,topic,title,
            CASE WHEN :search = '' THEN left(body,1200)
                 ELSE left(ts_headline('simple', body, terms.term,
                      'StartSel=[[, StopSel=]], MaxFragments=2'),1200)
            END AS excerpt,effective_from,effective_until
        FROM rag_policies, terms
        WHERE workspace_id=:ws AND dataset_id=:ds AND domain=:domain
          AND revoked_at IS NULL AND superseded_at IS NULL
          AND effective_from <= :as_of AND (effective_until IS NULL OR effective_until >= :as_of)
          AND (:topic = '' OR topic=:topic)
          AND (:search = '' OR search_text @@ terms.term)
        ORDER BY ts_rank(search_text, terms.term) DESC, created_at DESC, id LIMIT 5
    """, ws=ws, ds=dataset_id, domain=domain, as_of=as_of, search=normalize_search(search), topic=topic).mappings()
    return [PolicyReference(**row) for row in rows]


def policy_document(conn, workspace_id, policy_id, *, lock=False) -> PolicyDocument:
    suffix = "FOR UPDATE" if lock else ""
    row = query(conn, f"""
        SELECT id,dataset_id,domain,topic,title,body,left(body,1200) AS excerpt,
            effective_from,effective_until,revoked_at,superseded_at,supersedes_id
        FROM rag_policies WHERE workspace_id=:ws AND id=:id {suffix}
    """, ws=workspace_id, id=policy_id).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Policy not found")
    return PolicyDocument(**row)


def insert_policy(conn, workspace_id, user, data, supersedes_id=None) -> PolicyDocument:
    row = query(conn, """
        INSERT INTO rag_policies
            (workspace_id,dataset_id,domain,topic,title,body,search_text,effective_from,
             effective_until,supersedes_id)
        VALUES (:ws,:dataset_id,:domain,:topic,:title,:body,to_tsvector('simple', :search),
                :effective_from,:effective_until,:supersedes)
        RETURNING id,dataset_id,domain,topic,title,body,left(body,1200) AS excerpt,
            effective_from,effective_until,revoked_at,superseded_at,supersedes_id
    """, ws=workspace_id, search=normalize_search(f"{data.title} {data.body}"),
        supersedes=supersedes_id, **data.model_dump()).mappings().one()
    audit(conn, workspace_id, user, "rag.policy.revised" if supersedes_id else "rag.policy.created")
    return PolicyDocument(**row)


@router.post("/policies", status_code=201)
def create_policy(workspace_id: UUID, data: PolicyInput, conn: DB, user: Actor) -> PolicyDocument:
    membership(conn, workspace_id, user, {"owner", "administrator"})
    dataset(conn, workspace_id, data.dataset_id)
    return insert_policy(conn, workspace_id, user, data)


@router.get("/policies/{policy_id}")
def get_policy(workspace_id: UUID, policy_id: UUID, conn: DB, user: Actor,
               as_of: date | None = None) -> PolicyDocument:
    role = membership(conn, workspace_id, user)
    document = policy_document(conn, workspace_id, policy_id)
    if role not in {"owner", "administrator"}:
        day = as_of or date.today()
        if (document.revoked_at or document.superseded_at or document.effective_from > day
                or document.effective_until and document.effective_until < day):
            raise HTTPException(404, "Policy not found")
    return document


@router.put("/policies/{policy_id}")
def replace_policy(workspace_id: UUID, policy_id: UUID, data: PolicyInput,
                   conn: DB, user: Actor) -> PolicyDocument:
    membership(conn, workspace_id, user, {"owner", "administrator"})
    prior = policy_document(conn, workspace_id, policy_id, lock=True)
    if data.dataset_id != prior.dataset_id or data.domain != prior.domain:
        raise HTTPException(422, "Policy scope cannot change during replacement")
    if prior.revoked_at:
        raise HTTPException(409, "Policy has been revoked")
    if prior.superseded_at:
        successor_id = query(conn, """
            SELECT id FROM rag_policies WHERE workspace_id=:ws AND supersedes_id=:id
        """, ws=workspace_id, id=policy_id).scalar_one()
        successor = policy_document(conn, workspace_id, successor_id)
        if all(getattr(successor, field) == value for field, value in data.model_dump().items()):
            return successor
        raise HTTPException(409, "Policy has a newer revision")
    if all(getattr(prior, field) == value for field, value in data.model_dump().items()):
        return prior
    query(conn, """
        UPDATE rag_policies SET superseded_at=now() WHERE workspace_id=:ws AND id=:id
    """, ws=workspace_id, id=policy_id)
    return insert_policy(conn, workspace_id, user, data, supersedes_id=policy_id)


@router.delete("/policies/{policy_id}", status_code=204)
def revoke_policy(workspace_id: UUID, policy_id: UUID, conn: DB, user: Actor):
    membership(conn, workspace_id, user, {"owner", "administrator"})
    changed = query(conn, """
        UPDATE rag_policies SET revoked_at=now()
        WHERE workspace_id=:ws AND id=:id AND revoked_at IS NULL AND superseded_at IS NULL RETURNING id
    """, ws=workspace_id, id=policy_id).scalar_one_or_none()
    if changed is None:
        raise HTTPException(404, "Active policy not found")
    audit(conn, workspace_id, user, "rag.policy.revoked")
