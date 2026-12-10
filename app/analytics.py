from collections import defaultdict
from datetime import date
from decimal import Decimal, localcontext
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator

from app.data_studio import dataset
from app.database import query
from app.identity import DB, Actor, membership

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}", tags=["Analytics"])
MAX_SOURCE_ROWS = 5_000
Chart = Literal["line", "bar", "area", "pie", "donut", "scatter", "waterfall", "heatmap"]


class Period(BaseModel):
    date_field: str = "date"
    start: date
    end: date

    @model_validator(mode="after")
    def ordered(self):
        if self.start > self.end:
            raise ValueError("Reporting dates are reversed")
        return self


class AnalysisInput(Period):
    dataset_id: UUID
    dimension: str
    measure: str | None = None
    aggregate: Literal["sum", "mean", "count", "min", "max"] = "count"
    granularity: Literal["day", "month", "year"] | None = None
    chart: Chart = "bar"


class Evidence(BaseModel):
    record_id: UUID
    version: int


class Point(BaseModel):
    dimension: str | bool | None
    value: Decimal
    evidence: list[Evidence]


class AnalysisResult(BaseModel):
    dataset_id: UUID
    chart: Chart
    points: list[Point]


class FinancialInput(Period):
    dataset_id: UUID
    amount_field: str = "amount"
    kind_field: str = "kind"
    currency_field: str = "currency"
    basis_field: str = "basis"
    department_field: str | None = "department"
    customer_field: str | None = None
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    prior_start: date | None = None
    prior_end: date | None = None

    @model_validator(mode="after")
    def prior_period(self):
        if (self.prior_start is None) != (self.prior_end is None):
            raise ValueError("Supply both comparison dates")
        if self.prior_start and not self.prior_start <= self.prior_end < self.start:
            raise ValueError("Comparison period must precede the reporting period")
        return self


class FinancialMetrics(BaseModel):
    revenue: Decimal
    fixed_expenses: Decimal
    variable_expenses: Decimal
    cost_of_sales: Decimal
    gross_profit: Decimal
    net_profit: Decimal
    gross_margin: Decimal | None
    net_margin: Decimal | None
    cash_flow: Decimal
    expense_distribution: dict[str, Decimal]
    departmental_profit: dict[str, Decimal]
    revenue_concentration: Decimal | None
    evidence: list[Evidence]


class FinancialResult(BaseModel):
    dataset_id: UUID
    currency: str
    actual: FinancialMetrics
    budget: FinancialMetrics
    forecast: FinancialMetrics
    prior_actual: FinancialMetrics | None
    revenue_growth: Decimal | None
    budget_profit_variance: Decimal | None


def source_rows(conn, ws, ds, date_field, start, end):
    rows = query(conn, """
        SELECT id, version, data FROM records
        WHERE workspace_id=:ws AND dataset_id=:ds AND deleted_at IS NULL
          AND data->>:field BETWEEN :start AND :end
        ORDER BY id LIMIT :limit
    """, ws=ws, ds=ds, field=date_field, start=start.isoformat(), end=end.isoformat(),
        limit=MAX_SOURCE_ROWS + 1).all()
    if len(rows) > MAX_SOURCE_ROWS:
        raise HTTPException(422, "Period exceeds analytical row limit")
    return rows


def require_field(fields, name, accepted):
    if fields.get(name) not in accepted:
        raise HTTPException(422, f"Missing or incompatible analytics field: {name}")


def reporting_fields(conn, ws, req):
    fields = {f.key: f.type for f in dataset(conn, ws, req.dataset_id).fields}
    require_field(fields, req.date_field, {"date"})
    return fields


def evidence(row):
    return Evidence(record_id=row.id, version=row.version)


@router.post("/analytics/query", response_model=AnalysisResult)
def analyze(workspace_id: UUID, req: AnalysisInput, conn: DB, user: Actor):
    membership(conn, workspace_id, user)
    fields = reporting_fields(conn, workspace_id, req)
    require_field(fields, req.dimension, {"text", "category", "boolean", "date", "numeric"})
    if req.granularity:
        require_field(fields, req.dimension, {"date"})
    if req.aggregate != "count":
        require_field(fields, req.measure, {"numeric"})
    rows = source_rows(conn, workspace_id, req.dataset_id, req.date_field, req.start, req.end)
    groups = defaultdict(list)
    for row in rows:
        key = row.data[req.dimension]
        if key is not None and req.granularity:
            key = key[:{"day": 10, "month": 7, "year": 4}[req.granularity]]
        if req.aggregate == "count":
            groups[key].append((Decimal(1), evidence(row)))
        elif row.data[req.measure] is not None:
            groups[key].append((Decimal(row.data[req.measure]), evidence(row)))
    points = []
    for key in sorted(groups, key=str):
        values, refs = zip(*groups[key], strict=True)
        with localcontext(prec=40):
            measure = {"sum": sum, "min": min, "max": max, "count": sum,
                       "mean": lambda xs: sum(xs) / len(xs)}[req.aggregate](values)
        points.append(Point(dimension=key, value=measure, evidence=refs))
    return AnalysisResult(dataset_id=req.dataset_id, chart=req.chart, points=points)


kinds = {"revenue", "fixed_expense", "variable_expense", "cost_of_sales", "cash_in", "cash_out"}
bases = {"actual", "budget", "forecast"}


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def summarize(rows, req):
    totals = defaultdict(Decimal)
    departments = defaultdict(Decimal)
    customers = defaultdict(Decimal)
    attributable_revenue = Decimal(0)
    for row in rows:
        data = row.data
        kind = data[req.kind_field]
        amount = Decimal(data[req.amount_field])
        totals[kind] += amount
        if kind == "revenue":
            customer = data.get(req.customer_field)
            if customer:
                customers[customer] += amount
                attributable_revenue += amount
        if kind not in {"cash_in", "cash_out"} and data.get(req.department_field):
            departments[data[req.department_field]] += amount if kind == "revenue" else -amount
    revenue = totals["revenue"]
    expenses = {key: totals[key] for key in ("fixed_expense", "variable_expense", "cost_of_sales")}
    gross = revenue - expenses["cost_of_sales"]
    net = revenue - sum(expenses.values())
    concentration = ratio(max(customers.values()), revenue) if customers and attributable_revenue == revenue else None
    return FinancialMetrics(
        revenue=revenue, fixed_expenses=expenses["fixed_expense"], variable_expenses=expenses["variable_expense"],
        cost_of_sales=expenses["cost_of_sales"], gross_profit=gross, net_profit=net,
        gross_margin=ratio(gross, revenue), net_margin=ratio(net, revenue),
        cash_flow=totals["cash_in"] - totals["cash_out"], expense_distribution=expenses,
        departmental_profit=dict(departments), revenue_concentration=concentration,
        evidence=[evidence(row) for row in rows],
    )


def financial_rows(conn, ws, req, start, end):
    groups = defaultdict(list)
    for row in source_rows(conn, ws, req.dataset_id, req.date_field, start, end):
        data = row.data
        currency, basis = data[req.currency_field], data[req.basis_field]
        amount, kind = data[req.amount_field], data[req.kind_field]
        if currency != req.currency:
            raise HTTPException(422, "Reporting period contains rows outside the requested currency")
        if amount is None or Decimal(amount) < 0 or kind not in kinds or basis not in bases:
            raise HTTPException(422, "Financial row has invalid amount, kind, or reporting basis")
        groups[basis].append(row)
    return groups


def calculate_financial(conn, ws, req):
    with localcontext(prec=40):
        return _calculate_financial(conn, ws, req)


def _calculate_financial(conn, ws, req):
    fields = reporting_fields(conn, ws, req)
    require_field(fields, req.amount_field, {"currency"})
    for key in (req.kind_field, req.currency_field, req.basis_field):
        require_field(fields, key, {"category", "text"})
    for key in (req.department_field, req.customer_field):
        if key is not None:
            require_field(fields, key, {"category", "text"})
    groups = financial_rows(conn, ws, req, req.start, req.end)
    actual, budget, forecast = (summarize(groups[label], req) for label in ("actual", "budget", "forecast"))
    prior = None
    growth = None
    if req.prior_start:
        groups_prior = financial_rows(conn, ws, req, req.prior_start, req.prior_end)
        if groups_prior["actual"]:
            prior = summarize(groups_prior["actual"], req)
            growth = ratio(actual.revenue - prior.revenue, prior.revenue)
    return FinancialResult(
        dataset_id=req.dataset_id, currency=req.currency, actual=actual, budget=budget, forecast=forecast,
        prior_actual=prior, revenue_growth=growth,
        budget_profit_variance=actual.net_profit - budget.net_profit if budget.evidence else None,
    )


@router.post("/financial/summary", response_model=FinancialResult)
def financial_summary(workspace_id: UUID, req: FinancialInput, conn: DB, user: Actor):
    membership(conn, workspace_id, user)
    return calculate_financial(conn, workspace_id, req)
