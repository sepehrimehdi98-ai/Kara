from datetime import date, datetime
from io import BytesIO
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response
from openpyxl import Workbook
from pydantic import BaseModel
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen.canvas import Canvas

from app.analytics import FinancialInput, FinancialResult, calculate_financial
from app.database import query
from app.identity import DB, Actor, audit, membership

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}/reports", tags=["Reports"])


class ReportMetadata(BaseModel):
    id: UUID
    dataset_id: UUID
    version: int
    start_date: date
    end_date: date
    currency: str
    created_at: datetime


class Report(ReportMetadata):
    snapshot: FinancialResult


def report_by_id(conn, ws, report_id):
    row = query(conn, """
        SELECT id,dataset_id,version,start_date,end_date,currency,created_at,snapshot
        FROM reports WHERE workspace_id=:ws AND id=:id
    """, ws=ws, id=report_id).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Report not found")
    return Report(**row)


@router.post("", status_code=201)
def create_report(workspace_id: UUID, req: FinancialInput, conn: DB, user: Actor) -> Report:
    membership(conn, workspace_id, user, {"owner", "administrator", "analyst"})
    snapshot = calculate_financial(conn, workspace_id, req)
    lock_key = f"reports:{workspace_id}:{req.dataset_id}:{req.start}:{req.end}:{req.currency}"
    query(conn, "SELECT pg_advisory_xact_lock(hashtextextended(:label, 0))", label=lock_key)
    row = query(conn, """
        INSERT INTO reports(workspace_id,dataset_id,version,start_date,end_date,currency,snapshot)
        SELECT :ws,:ds,coalesce(max(version),0)+1,:start,:end,:currency,CAST(:snapshot AS jsonb)
        FROM reports WHERE workspace_id=:ws AND dataset_id=:ds AND start_date=:start
            AND end_date=:end AND currency=:currency
        RETURNING id,dataset_id,version,start_date,end_date,currency,created_at,snapshot
    """, ws=workspace_id, ds=req.dataset_id, start=req.start, end=req.end, currency=req.currency,
        snapshot=snapshot.model_dump_json()).mappings().one()
    audit(conn, workspace_id, user, "report.generated")
    return Report(**row)


@router.get("")
def list_reports(workspace_id: UUID, conn: DB, user: Actor,
                 offset: Annotated[int, Query(ge=0)] = 0,
                 limit: Annotated[int, Query(ge=1, le=100)] = 50) -> list[ReportMetadata]:
    membership(conn, workspace_id, user)
    return [ReportMetadata(**row) for row in query(conn, """
        SELECT id,dataset_id,version,start_date,end_date,currency,created_at
        FROM reports WHERE workspace_id=:ws
        ORDER BY created_at DESC,id OFFSET :offset LIMIT :limit
    """, ws=workspace_id, offset=offset, limit=limit).mappings()]


@router.get("/{report_id}")
def get_report(workspace_id: UUID, report_id: UUID, conn: DB, user: Actor) -> Report:
    membership(conn, workspace_id, user)
    return report_by_id(conn, workspace_id, report_id)


def export_rows(report):
    result = report.snapshot
    yield ("Reporting period", str(report.start_date), str(report.end_date))
    yield ("Currency", report.currency)
    yield ("Metric", "Actual", "Budget", "Forecast")
    for field in ("revenue", "fixed_expenses", "variable_expenses", "cost_of_sales", "gross_profit",
                  "net_profit", "cash_flow"):
        yield (field.replace("_", " ").capitalize(), *[
            format(getattr(basis, field), "f") if basis.evidence else ""
            for basis in [result.actual, result.budget, result.forecast]
        ])


@router.get("/{report_id}/export", response_class=Response, responses={200: {"content": {
    "application/pdf": {"schema": {"type": "string", "format": "binary"}},
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {
        "schema": {"type": "string", "format": "binary"},
    },
}}})
def export_report(workspace_id: UUID, report_id: UUID, format: Literal["pdf", "xlsx"], conn: DB,
                  user: Actor) -> Response:
    membership(conn, workspace_id, user)
    report = report_by_id(conn, workspace_id, report_id)
    content = BytesIO()
    if format == "xlsx":
        workbook = Workbook()
        workbook.active.title = "Financial summary"
        for row in export_rows(report):
            workbook.active.append(row)
        evidence = workbook.create_sheet("Evidence")
        evidence.append(["Basis", "Record", "Revision"])
        for label in ("actual", "budget", "forecast", "prior_actual"):
            metrics = getattr(report.snapshot, label)
            for ref in metrics.evidence if metrics else []:
                evidence.append([label, str(ref.record_id), ref.version])
        workbook.save(content)
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        pdf = Canvas(content, pagesize=letter)
        pdf.setTitle("Financial summary")
        pdf.drawString(40, 750, "Financial summary")
        pdf.setFont("Helvetica", 9)
        for index, row in enumerate(export_rows(report), 1):
            for column, cell in enumerate(row):
                pdf.drawString(40 + column * 138, 750 - index * 24, cell)
        pdf.drawString(40, 460, f"Report {report.id} · Version {report.version}")
        pdf.showPage()
        pdf.save()
        media = "application/pdf"
    return Response(content.getvalue(), media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="report-{report.id}.{format}"'})
