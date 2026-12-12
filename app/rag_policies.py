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


@router.get("/policies")
def list_policies(workspace_id: UUID, dataset_id: UUID, domain: Domain, conn: DB, user: Actor,
                  offset: Annotated[int, Query(ge=0)] = 0,
                  limit: Annotated[int, Query(ge=1, le=100)] = 50) -> list[PolicyView]:
    membership(conn, workspace_id, user, {"owner", "administrator"})
    dataset(conn, workspace_id, dataset_id)
    rows = query(conn, """
        SELECT id,dataset_id,domain,topic,title,left(body,1200) AS excerpt,effective_from,
            effective_until,revoked_at
        FROM rag_policies
        WHERE workspace_id=:ws AND dataset_id=:ds AND domain=:domain
        ORDER BY created_at DESC,id OFFSET :offset LIMIT :limit
    """, ws=workspace_id, ds=dataset_id, domain=domain, offset=offset, limit=limit).mappings()
    return [PolicyView(**row) for row in rows]


def normalize_search(text: str) -> str:
    return text.translate(str.maketrans({"ك": "ک", "ي": "ی", "ى": "ی", "\u200c": " "}))


def retrieve_policies(conn, ws, dataset_id, domain, as_of, search) -> list[PolicyReference]:
    rows = query(conn, """
        WITH terms AS (SELECT plainto_tsquery('simple', :search) AS term)
        SELECT id,topic,title,left(body,1200) AS excerpt,effective_from,effective_until
        FROM rag_policies, terms
        WHERE workspace_id=:ws AND dataset_id=:ds AND domain=:domain AND revoked_at IS NULL
          AND effective_from <= :as_of AND (effective_until IS NULL OR effective_until >= :as_of)
          AND (:search = '' OR search_text @@ terms.term)
        ORDER BY ts_rank(search_text, terms.term) DESC, created_at DESC, id LIMIT 5
    """, ws=ws, ds=dataset_id, domain=domain, as_of=as_of, search=normalize_search(search)).mappings()
    return [PolicyReference(**row) for row in rows]


@router.post("/policies", status_code=201)
def create_policy(workspace_id: UUID, data: PolicyInput, conn: DB, user: Actor) -> PolicyReference:
    membership(conn, workspace_id, user, {"owner", "administrator"})
    dataset(conn, workspace_id, data.dataset_id)
    row = query(conn, """
        INSERT INTO rag_policies
            (workspace_id,dataset_id,domain,topic,title,body,search_text,effective_from,effective_until)
        VALUES (:ws,:dataset_id,:domain,:topic,:title,:body,to_tsvector('simple', :search),
                :effective_from,:effective_until)
        RETURNING id,topic,title,left(body,1200) AS excerpt,effective_from,effective_until
    """, ws=workspace_id, search=normalize_search(f"{data.title} {data.body}"), **data.model_dump()).mappings().one()
    audit(conn, workspace_id, user, "rag.policy.created")
    return PolicyReference(**row)


@router.delete("/policies/{policy_id}", status_code=204)
def revoke_policy(workspace_id: UUID, policy_id: UUID, conn: DB, user: Actor):
    membership(conn, workspace_id, user, {"owner", "administrator"})
    changed = query(conn, """
        UPDATE rag_policies SET revoked_at=now()
        WHERE workspace_id=:ws AND id=:id AND revoked_at IS NULL RETURNING id
    """, ws=workspace_id, id=policy_id).scalar_one_or_none()
    if changed is None:
        raise HTTPException(404, "Active policy not found")
    audit(conn, workspace_id, user, "rag.policy.revoked")
