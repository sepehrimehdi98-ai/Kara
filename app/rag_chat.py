import re
from datetime import date
from decimal import Decimal, localcontext
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator

from app.analytics import Evidence, evidence
from app.data_studio import dataset
from app.database import query
from app.identity import DB, Actor, audit, membership
from app.rag import AnalysisRequest, actions, domain_facts
from app.rag_policies import PolicyReference, normalize_search, retrieve_policies
from app.verification import verify

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/rag", tags=["Domain Analyst"])

Intent = Literal["summary", "risk", "next_steps", "policies", "comparison"]
Language = Literal["en", "fa"]


class ConversationContext(AnalysisRequest):
    baseline_as_of: date | None = None
    language: Language = "en"
    request_ai: Literal[False] = False

    @model_validator(mode="after")
    def validate_baseline(self):
        if self.baseline_as_of is not None and self.baseline_as_of >= self.as_of:
            raise ValueError("Comparison snapshot must precede the current snapshot")
        return self

    def baseline(self) -> AnalysisRequest | None:
        if self.baseline_as_of is None:
            return None
        span = self.forecast_end - self.as_of if self.forecast_end else None
        shifted = self.baseline_as_of + span if span else None
        return AnalysisRequest(**(self.model_dump(exclude={"baseline_as_of", "language"}) | {
            "as_of": self.baseline_as_of,
            "forecast_end": shifted,
        }))


class ChatInput(BaseModel):
    conversation_id: UUID | None = None
    context: ConversationContext | None = None
    question: str = Field(max_length=1000, pattern=r"\S")
    intent: Intent | None = None

    @model_validator(mode="after")
    def validate_mode(self):
        if (self.conversation_id is None) == (self.context is None):
            raise ValueError("Provide either an existing conversation or a new context")
        if chr(0) in self.question:
            raise ValueError("Question contains an unsupported character")
        return self


class ChatAnswer(BaseModel):
    conversation_id: UUID
    context: ConversationContext
    intent: Intent | None
    status: Literal["answered", "clarification", "insufficient"]
    answer: str
    metrics: dict[str, Decimal] = Field(default_factory=dict)
    baseline_metrics: dict[str, Decimal] = Field(default_factory=dict)
    changes: dict[str, Decimal] = Field(default_factory=dict)
    evidence: list[Evidence] = Field(default_factory=list)
    baseline_evidence: list[Evidence] = Field(default_factory=list)
    policies: list[PolicyReference] = Field(default_factory=list)
    verification: Literal["insufficient","verified_metrics","policy_reference","suggestion","clarification"] = "insufficient"
    next_questions: list[str] = Field(default_factory=list)


intent_phrases = {
    "comparison": ("compare", "comparison", "change", "previous", "trend", "روند", "نسبت به", "مقایسه", "تغییر", "دوره قبل"),
    "policies": ("policy", "policies", "document", "documents", "procedure", "رویه", "سیاست", "سند", "مستندات"),
    "next_steps": ("action", "recommend", "next step", "what should", "what can", "اقدام", "پیشنهاد", "چکار", "چه کار"),
    "risk": ("risk", "risks", "alert", "alerts", "shortfall", "exposure", "کسری", "هشدارها", "warning", "warnings", "why",
             "ریسک", "ریسکی", "هشدار", "خطر", "خطری", "چرا"),
    "summary": ("summary", "summarize", "overview", "overdue", "receivables", "balance", "cash",
                "خلاصه", "وضعیت نقدینگی", "مطالبات", "معوق", "aging", "concentration", "forecast", "تمرکز", "الگو", "پیش بینی", "سررسید", "مانده", "نقدینگی"),
}
followups = {"tell me more", "more", "explain more", "ادامه", "بیشتر بگو", "بیشتر توضیح بده"}
questions = {
    "en": ["Summarize the data", "What risks do you see?", "What should I review?", "Show the policy"],
    "fa": ["خلاصهٔ داده‌ها چیست؟", "چه ریسکی وجود دارد؟", "چه اقدامی پیشنهاد می‌دهید؟", "رویه چیست؟"],
}


def resolve_intent(question, previous):
    normalized = " ".join(normalize_search(question.casefold()).split()).strip(" ?؟!.")
    if normalized in followups:
        return previous
    for intent, phrases in intent_phrases.items():
        if any(re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", normalized) for phrase in phrases):
            return intent
    return None


def load_conversation(conn, workspace_id, user, conversation_id):
    row = query(conn, """
        SELECT context,last_intent FROM analyst_conversations
        WHERE workspace_id=:ws AND user_id=:user AND id=:id FOR UPDATE
    """, ws=workspace_id, user=user, id=conversation_id).one_or_none()
    if row is None:
        raise HTTPException(404, "Conversation not found")
    return ConversationContext.model_validate(row.context), row.last_intent


def policy_topic(question):
    synonyms = {
        "collections": ("وصول", "collections", "debt collection"),
        "invoice_dispute": ("اعتراض", "اختلاف فاکتور", "dispute", "disputed"),
        "payment_schedule": ("زمان بندی پرداخت", "payment schedule", "payment timing"),
        "cash_reserve": ("ذخیره", "reserve", "reserves"),
    }
    matches = [topic for topic, terms in synonyms.items() if any(
        re.search(rf"(?<!\w){re.escape(term)}(?!\w)", question) for term in terms)]
    return matches[0] if len(matches) == 1 else ""


def answer_question(conn, workspace_id, context, result, topic_filter=""):
    fa = context.language == "fa"
    intent = result.intent
    if intent is None:
        result.status = "clarification"
        result.answer = ("می‌توانید دربارهٔ خلاصه، ریسک، اقدام بعدی، رویه یا مقایسهٔ دوره‌ها بپرسید."
                         if fa else "Ask for a summary, risks, next steps, policies, or a period comparison.")
        return

    if intent in {"policies", "next_steps", "risk"}:
        result.policies = retrieve_policies(conn, workspace_id, context.dataset_id, context.domain,
                                            context.as_of, context.search, topic_filter)
    if intent == "policies":
        result.status = "answered" if result.policies else "insufficient"
        if fa:
            result.answer = "رویه‌های معتبر مرتبط در منابع آمده‌اند." if result.policies else "رویهٔ معتبری پیدا نشد."
        else:
            result.answer = ("The cited sources contain the applicable policies."
                             if result.policies else "No applicable policy was found in the selected scope.")
        return

    baseline = context.baseline() if intent == "comparison" else None
    if intent == "comparison" and baseline is None:
        result.status = "clarification"
        result.answer = ("برای مقایسه تاریخ مبنا را وارد کنید." if fa
                         else "Start a conversation with a baseline date to compare periods.")
        return

    rows, result.metrics, finding, first_low = domain_facts(conn, workspace_id, context)
    if not result.metrics:
        result.status = "insufficient"
        result.answer = ("دادهٔ کافی برای این بازه وجود ندارد." if fa
                         else "The selected snapshot or forecast has insufficient data.")
        return
    result.evidence = [evidence(row) for row in rows]

    if intent in {"summary", "risk", "next_steps"}:
        with localcontext(prec=40):
            pattern = describe_pattern(context, rows, result.metrics, first_low)

    if intent == "comparison":
        baseline_rows, result.baseline_metrics, _, _ = domain_facts(conn, workspace_id, baseline)
        if not result.baseline_metrics:
            result.status = "insufficient"
            result.answer = ("دادهٔ دورهٔ مبنا کافی نیست." if fa else "The baseline has insufficient data.")
            return
        result.baseline_evidence = [evidence(row) for row in baseline_rows]
        with localcontext(prec=40):
            result.changes = {key: value - result.baseline_metrics[key] for key, value in result.metrics.items()}
        result.answer = ("تغییر شاخص‌ها نسبت به دورهٔ مبنا در جدول آمده است." if fa
                         else "The metric changes show the current period minus the baseline.")
    elif intent == "risk":
        if finding:
            result.answer = (
                ("مطالبات سررسیدگذشته از آستانه بالاتر است." if context.domain == "receivables"
                 else "کمترین ماندهٔ پیش‌بینی‌شده پایین‌تر از حد ذخیره است.")
                if fa else finding.description
            )
            result.metrics.update(finding.supporting_metrics)
        else:
            result.answer = ("شاخص از آستانهٔ انتخابی عبور نکرده است." if fa
                             else "The selected indicator did not cross its configured threshold.")
    elif intent == "next_steps":
        topic = "collections" if context.domain == "receivables" else "payment_schedule"
        if not finding:
            result.answer = ("در بازبینی بعدی همین شاخص را دوباره بررسی کنید." if fa
                             else "Recheck the indicator at the next review.")
        elif fa:
            result.answer = ("تحویل سفارش را تأیید و فاکتورهای معوق را برای پیگیری اولویت‌بندی کنید."
                             if context.domain == "receivables"
                             else "زمان‌بندی و اولویت پرداخت‌های پیش‌بینی‌شده را بازبینی کنید.")
        else:
            result.answer = actions[topic][1]
    elif context.domain == "receivables":
        overdue = format(result.metrics["overdue_amount"], "f")
        count = int(result.metrics["overdue_count"])
        result.answer = (f"مبلغ معوق {overdue} {context.currency} است و به {count} فاکتور مربوط می‌شود." if fa
                         else f"The overdue balance is {overdue} {context.currency} across {count} invoices.")
    else:
        minimum = format(result.metrics["minimum_projected_cash"], "f")
        end = context.forecast_end.isoformat()
        result.answer = (f"کمترین ماندهٔ پیش‌بینی‌شده تا {end} برابر با {minimum} {context.currency} است." if fa
                         else f"The minimum projected cash balance through {end} is {minimum} {context.currency}.")

    if intent in {"summary", "risk", "next_steps"}:
        result.answer += " " + pattern


def describe_pattern(context, rows, metrics, when):
    """Describe observed concentrations or daily cash lows without inferring causes."""
    fa = context.language == "fa"
    if context.domain == "receivables":
        overdue = metrics["overdue_amount"]
        if not overdue:
            return "مطالبات معوقی ثبت نشده است." if fa else "No overdue balance was recorded."
        aged = sum(Decimal(row.data["open_amount"]) for row in rows
                   if (context.as_of - date.fromisoformat(row.data["due_date"])).days >= 30)
        share = overdue * 100 / metrics["open_amount"]
        if fa:
            return (f"سهم معوق از کل مانده {share:.2f}٪ است. مبلغ معوق با تأخیر حداقل ۳۰ روز "
                    f"{aged:f} {context.currency} است.")
        return (f"{share:.2f}% of the open balance is overdue. "
                f"At least 30 days overdue: {aged:f} {context.currency}.")
    low = metrics["minimum_projected_cash"]
    gap = max(Decimal(0), context.threshold - low)
    if fa:
        return f"اولین تاریخ کمترین مانده {when} و کسری نسبت به حد ذخیره {gap:f} {context.currency} است."
    return f"First cash low on {when}. Reserve shortfall: {gap:f} {context.currency}."


@router.post("/chat")
def ask(workspace_id: UUID, data: ChatInput, conn: DB, user: Actor) -> ChatAnswer:
    membership(conn, workspace_id, user)
    conversation_id = data.conversation_id
    if conversation_id is not None:
        context, previous = load_conversation(conn, workspace_id, user, conversation_id)
    else:
        context = data.context
        previous = None
        # The composite foreign key also rejects a dataset outside the workspace.
        dataset(conn, workspace_id, context.dataset_id)
        conversation_id = query(conn, """
            INSERT INTO analyst_conversations(workspace_id,user_id,dataset_id,context)
            VALUES (:ws,:user,:ds,CAST(:context AS jsonb)) RETURNING id
        """, ws=workspace_id, user=user, ds=context.dataset_id, context=context.model_dump_json()).scalar_one()
    intent = data.intent or resolve_intent(data.question, previous)
    # Do not silently answer a different domain or imply causality.
    normalized = normalize_search(data.question.casefold())
    other = ("liquidity", "cash flow", "نقدینگی", "جریان نقد") if context.domain == "receivables" else (
        "receivables", "invoices", "مطالبات", "فاکتور")
    wrong_domain = any(term in normalized for term in other)
    unsupported = any(term in normalized for term in (
        "سود", "مالیات", "حقوق", "فروش", "profit", "salary", "tax", "revenue", "sales"))
    if wrong_domain or unsupported:
        intent = None
    result = ChatAnswer(conversation_id=conversation_id, context=context, intent=intent, status="answered",
                        answer="", next_questions=questions[context.language])
    answer_question(conn, workspace_id, context, result, policy_topic(normalized) if intent == "policies" else "")
    if wrong_domain:
        result.answer = ("مجموعه‌دادهٔ متناسب با پرسش را انتخاب کنید." if context.language == "fa"
                         else "Choose a dataset matching the requested domain.")
    elif result.status == "answered" and ("why" in normalized or "چرا" in normalized):
        result.answer += (" این داده‌ها علت را اثبات نمی‌کنند." if context.language == "fa"
                          else "These observations do not establish a cause.")
    verify(conn, workspace_id, result)
    if result.status == "answered":
        result.verification = {"policies": "policy_reference", "next_steps": "suggestion"}.get(intent, "verified_metrics")
    else:
        result.verification = result.status
    audit(conn, workspace_id, user, "chat." + result.status)
    if result.status == "answered":
        query(conn, """
            UPDATE analyst_conversations SET last_intent=:intent
            WHERE workspace_id=:ws AND user_id=:user AND id=:id
        """, ws=workspace_id, user=user, id=conversation_id, intent=intent)
    return result


@router.delete("/chat/{conversation_id}", status_code=204)
def delete_chat(workspace_id: UUID, conversation_id: UUID, conn: DB, user: Actor):
    membership(conn, workspace_id, user)
    deleted = query(conn, """
        DELETE FROM analyst_conversations WHERE workspace_id=:ws AND user_id=:user AND id=:id
        RETURNING id
    """, ws=workspace_id, user=user, id=conversation_id).scalar_one_or_none()
    if deleted is None:
        raise HTTPException(404, "Conversation not found")
