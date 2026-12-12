import csv
import hashlib
import io
import json
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, localcontext
from typing import Annotated, Literal
from uuid import UUID
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from defusedxml.common import DefusedXmlException
from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.exc import IntegrityError

from app.database import query
from app.identity import DB, Actor, audit, membership

router = APIRouter(prefix="/api/v1/workspaces/{workspace_id}", tags=["Data Studio"])
writers = {"owner", "administrator", "analyst"}
Cell = str | int | float | bool | None


class FieldDefinition(BaseModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]{0,62}$")
    type: Literal["text", "numeric", "currency", "date", "boolean", "category"]
    required: bool = True
    categories: list[str] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def check_categories(self):
        if self.type == "category" and (not self.categories or len(set(self.categories)) != len(self.categories)):
            raise ValueError("Categories must be nonempty and unique")
        return self


class DatasetInput(BaseModel):
    name: str = Field(min_length=1, max_length=120, pattern=r"\S")
    fields: list[FieldDefinition] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def unique_keys(self):
        if len({field.key for field in self.fields}) != len(self.fields):
            raise ValueError("Field keys must be unique")
        return self


class DatasetView(DatasetInput):
    id: UUID
    created_at: datetime


class RecordInput(BaseModel):
    data: dict[str, Cell] = Field(max_length=100)


class RecordUpdate(RecordInput):
    version: int = Field(ge=1)


class RecordView(RecordInput):
    id: UUID
    version: int
    created_at: datetime
    source: dict


class RecordPage(BaseModel):
    items: list[RecordView]
    offset: int
    limit: int
    has_more: bool


class Revision(RecordInput):
    version: int
    actor_id: UUID
    operation: str
    occurred_at: datetime


class ImportErrorItem(BaseModel):
    row: int
    detail: str


class ImportResult(BaseModel):
    imported: int
    errors: list[ImportErrorItem]


templates = [
    DatasetInput(name="Financial transactions", fields=[
        FieldDefinition(key="date", type="date"), FieldDefinition(key="amount", type="currency"),
        FieldDefinition(key="currency", type="text"),
        FieldDefinition(key="kind", type="category", categories=[
            "revenue", "fixed_expense", "variable_expense", "cost_of_sales", "cash_in", "cash_out",
        ]),
        FieldDefinition(key="basis", type="category", categories=["actual", "budget", "forecast"]),
        FieldDefinition(key="department", type="text", required=False),
    ]),
    DatasetInput(name="Operational metrics", fields=[
        FieldDefinition(key="date", type="date"), FieldDefinition(key="metric", type="text"),
        FieldDefinition(key="value", type="numeric"),
    ]),
    DatasetInput(name="Receivables snapshot", fields=[
        FieldDefinition(key="snapshot_date", type="date"), FieldDefinition(key="invoice_id", type="text"),
        FieldDefinition(key="due_date", type="date"), FieldDefinition(key="open_amount", type="currency"),
        FieldDefinition(key="currency", type="text"),
    ]),
    DatasetInput(name="Liquidity forecast", fields=[
        FieldDefinition(key="date", type="date"), FieldDefinition(key="amount", type="currency"),
        FieldDefinition(key="currency", type="text"),
        FieldDefinition(key="kind", type="category", categories=["opening_balance", "cash_in", "cash_out"]),
    ]),
]


def normalize_cell(field, value, imported=False):
    if field.type in {"text", "category"}:
        if not isinstance(value, str) or len(value) > 4000 or "\x00" in value:
            raise ValueError("Invalid text")
        if field.type == "category" and value not in field.categories:
            raise ValueError("Unknown category")
        return value
    if field.type in {"numeric", "currency"}:
        if isinstance(value, bool) or (field.type == "currency" and isinstance(value, float) and not imported):
            raise ValueError("Expected a decimal string or integer for currency")
        number = Decimal(str(value))
        if not number.is_finite() or number.adjusted() > 19 or number.as_tuple().exponent < -8:
            raise ValueError("Number outside supported precision")
        with localcontext(prec=40):
            return format(number.normalize(), "f") if number else "0"
    if field.type == "date":
        if isinstance(value, datetime) and imported:
            value = value.date().isoformat()
        return date.fromisoformat(value).isoformat()
    if isinstance(value, bool):
        return value
    if imported and isinstance(value, str) and value.lower() in {"true", "false"}:
        return value.lower() == "true"
    raise ValueError("Expected boolean")


def normalize(fields, data, imported=False):
    if data.keys() - {field.key for field in fields}:
        raise ValueError("Unknown field")
    result = {}
    for field in fields:
        value = data.get(field.key)
        if value is None or (imported and value == ""):
            if field.required:
                raise ValueError(f"{field.key} is required")
            result[field.key] = None
            continue
        try:
            result[field.key] = normalize_cell(field, value, imported)
        except (ValueError, TypeError, InvalidOperation) as exc:
            raise ValueError(f"Invalid value for {field.key}") from exc
    return result


def normalized_json(fields, data, imported=False):
    payload = json.dumps(normalize(fields, data, imported), sort_keys=True, separators=(",", ":"))
    return payload, hashlib.sha256(payload.encode()).hexdigest()


def dataset(conn, workspace_id, dataset_id):
    row = query(conn, """
        SELECT id,name,fields,created_at FROM datasets WHERE workspace_id=:ws AND id=:ds
    """, ws=workspace_id, ds=dataset_id).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Dataset not found")
    return DatasetView(**row)


def insert_record(conn, ws, ds, data, fingerprint, source):
    return query(conn, """
        INSERT INTO records(workspace_id,dataset_id,data,fingerprint,source)
        VALUES (:ws,:ds,CAST(:data AS jsonb),:fingerprint,CAST(:source AS jsonb))
        ON CONFLICT DO NOTHING RETURNING id,data,version,created_at,source
    """, ws=ws, ds=ds, data=data, fingerprint=fingerprint,
        source=json.dumps(source)).mappings().one_or_none()


def revision(conn, ws, ds, row, user, operation):
    query(conn, """
        INSERT INTO record_revisions(workspace_id,dataset_id,record_id,version,data,actor_id,operation)
        VALUES (:ws,:ds,:id,:version,CAST(:data AS jsonb),:actor,:operation)
    """, ws=ws, ds=ds, id=row["id"], version=row["version"], data=json.dumps(row["data"]),
        actor=user, operation=operation)


@router.get("/dataset-templates")
def list_templates(workspace_id: UUID, conn: DB, user: Actor) -> list[DatasetInput]:
    membership(conn, workspace_id, user)
    return templates


@router.post("/datasets", status_code=201)
def create_dataset(workspace_id: UUID, data: DatasetInput, conn: DB, user: Actor) -> DatasetView:
    membership(conn, workspace_id, user, writers)
    row = query(conn, """
        INSERT INTO datasets(workspace_id,name,fields) VALUES (:ws,:name,CAST(:fields AS jsonb))
        ON CONFLICT DO NOTHING RETURNING id,created_at
    """, ws=workspace_id, name=data.name, fields=json.dumps(data.model_dump()["fields"])).mappings().one_or_none()
    if row is None:
        raise HTTPException(409, "Dataset name already exists")
    audit(conn, workspace_id, user, "dataset.created")
    return DatasetView(**row, **data.model_dump())


@router.get("/datasets")
def list_datasets(workspace_id: UUID, conn: DB, user: Actor, offset: Annotated[int, Query(ge=0)] = 0,
                  limit: Annotated[int, Query(ge=1, le=100)] = 50) -> list[DatasetView]:
    membership(conn, workspace_id, user)
    return [DatasetView(**row) for row in query(conn, """
        SELECT id,name,fields,created_at FROM datasets WHERE workspace_id=:ws
        ORDER BY id OFFSET :offset LIMIT :limit
    """, ws=workspace_id, offset=offset, limit=limit).mappings()]


@router.get("/datasets/{dataset_id}")
def get_dataset(workspace_id: UUID, dataset_id: UUID, conn: DB, user: Actor) -> DatasetView:
    membership(conn, workspace_id, user)
    return dataset(conn, workspace_id, dataset_id)


@router.post("/datasets/{dataset_id}/records", status_code=201)
def create_record(workspace_id: UUID, dataset_id: UUID, data: RecordInput, conn: DB, user: Actor) -> RecordView:
    return add_records(workspace_id, dataset_id, [data], conn, user)[0]


@router.post("/datasets/{dataset_id}/records/bulk", status_code=201)
def add_records(workspace_id: UUID, dataset_id: UUID, data: Annotated[list[RecordInput], Field(min_length=1, max_length=500)],
                conn: DB, user: Actor) -> list[RecordView]:
    membership(conn, workspace_id, user, writers)
    fields = dataset(conn, workspace_id, dataset_id).fields
    result = []
    for item in data:
        try:
            payload, fingerprint = normalized_json(fields, item.data)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        row = insert_record(conn, workspace_id, dataset_id, payload, fingerprint, {"kind": "manual"})
        if row is None:
            raise HTTPException(409, "Duplicate record")
        revision(conn, workspace_id, dataset_id, row, user, "created")
        result.append(RecordView(**row))
    audit(conn, workspace_id, user, "records.created")
    return result


@router.get("/datasets/{dataset_id}/records")
def list_records(workspace_id: UUID, dataset_id: UUID, conn: DB, user: Actor,
                 offset: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=200)] = 50,
                 search: Annotated[str, Query(max_length=100)] = "",
                 sort: Literal["oldest", "newest"] = "newest", field: str | None = None,
                 value: Annotated[str | None, Query(max_length=4000)] = None) -> RecordPage:
    membership(conn, workspace_id, user)
    fields = dataset(conn, workspace_id, dataset_id).fields
    direction = "ASC" if sort == "oldest" else "DESC"
    if (field is None) != (value is None) or (field is not None and field not in {f.key for f in fields}):
        raise HTTPException(422, "Provide a valid field and filter value")
    rows = query(conn, f"""
        SELECT id,data,version,created_at,source FROM records
        WHERE workspace_id=:ws AND dataset_id=:ds AND deleted_at IS NULL
            AND strpos(lower(CAST(data AS text)), lower(:search)) > 0
            AND (CAST(:field AS text) IS NULL OR data->>CAST(:field AS text)=:value)
        ORDER BY created_at {direction}, id {direction} OFFSET :offset LIMIT :limit
    """, ws=workspace_id, ds=dataset_id, search=search, field=field, value=value,
        offset=offset, limit=limit + 1).mappings().all()
    return RecordPage(items=[RecordView(**row) for row in rows[:limit]], offset=offset,
                      limit=limit, has_more=len(rows) > limit)


def change_record(conn, ws, ds, record_id, user, version, data=None):
    membership(conn, ws, user, writers)
    existing = query(conn, """
        SELECT version FROM records WHERE workspace_id=:ws AND dataset_id=:ds AND id=:id
          AND deleted_at IS NULL FOR UPDATE
    """, ws=ws, ds=ds, id=record_id).scalar_one_or_none()
    if existing is None:
        raise HTTPException(404, "Record not found")
    if version != existing:
        raise HTTPException(409, "Record version changed")
    if data is None:
        change, params, operation = "deleted_at=now()", {}, "deleted"
    else:
        try:
            payload, fingerprint = normalized_json(dataset(conn, ws, ds).fields, data)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        change = "data=CAST(:data AS jsonb), fingerprint=:fingerprint"
        params, operation = {"data": payload, "fingerprint": fingerprint}, "updated"
    try:
        row = query(conn, f"""
            UPDATE records SET version=version+1, {change}
            WHERE workspace_id=:ws AND dataset_id=:ds AND id=:id
            RETURNING id,data,version,created_at,source
        """, ws=ws, ds=ds, id=record_id, **params).mappings().one()
    except IntegrityError as exc:
        if getattr(exc.orig, "sqlstate", None) != "23505":
            raise
        raise HTTPException(409, "Duplicate record") from exc
    revision(conn, ws, ds, row, user, operation)
    audit(conn, ws, user, f"record.{operation}")
    return row


@router.patch("/datasets/{dataset_id}/records/{record_id}")
def update_record(workspace_id: UUID, dataset_id: UUID, record_id: UUID,
                  data: RecordUpdate, conn: DB, user: Actor) -> RecordView:
    return RecordView(**change_record(conn, workspace_id, dataset_id, record_id,
                                      user, data.version, data.data))


@router.delete("/datasets/{dataset_id}/records/{record_id}", status_code=204)
def delete_record(workspace_id: UUID, dataset_id: UUID, record_id: UUID,
                  version: Annotated[int, Query(ge=1)], conn: DB, user: Actor):
    change_record(conn, workspace_id, dataset_id, record_id, user, version)


@router.get("/datasets/{dataset_id}/records/{record_id}/revisions")
def list_revisions(workspace_id: UUID, dataset_id: UUID, record_id: UUID, conn: DB, user: Actor,
                   after: Annotated[int, Query(ge=0)] = 0) -> list[Revision]:
    membership(conn, workspace_id, user)
    return [Revision(**row) for row in query(conn, """
        SELECT version,data,actor_id,operation,occurred_at FROM record_revisions
        WHERE workspace_id=:ws AND dataset_id=:ds AND record_id=:id AND version>:after
        ORDER BY version LIMIT 100
    """, ws=workspace_id, ds=dataset_id, id=record_id, after=after).mappings()]


def read_rows(raw, suffix):
    if suffix == "csv":
        yield from csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        return
    if suffix != "xlsx":
        raise ValueError("Expected CSV or XLSX")
    with ZipFile(io.BytesIO(raw)) as archive:
        members = archive.infolist()
        if len(members) > 150 or sum(member.file_size for member in members) > 20_000_000:
            raise ValueError("Workbook exceeds unpacking limits")
    workbook = load_workbook(io.BytesIO(raw), read_only=True, keep_links=False, data_only=False)
    try:
        sheet = workbook.worksheets[0]
        if (sheet.max_column or 0) > 100 or (sheet.max_row or 0) > 501:
            raise ValueError("Workbook exceeds row or column limit")
        for cells in sheet.iter_rows():
            if any(cell.data_type in {"f","e"} for cell in cells):
                raise ValueError("Convert spreadsheet formulas and errors to verified values before importing")
            yield tuple(cell.value for cell in cells)
    finally:
        workbook.close()


aliases = {
    "amount": {"مبلغ","مقدار پولی","transaction amount"},
    "revenue": {"درآمد حاصل از فروش","مبلغ فروش","sales revenue","sales amount"},
    "net_sales": {"فروش خالص","net sales"},
    "date": {"تاریخ","تاریخ تراکنش","transaction date"},
    "currency": {"واحد پول","ارز","currency code"},
    "open_amount": {"مانده بدهی مشتری","مانده باز","open balance"},
    "due_date": {"سررسید","تاریخ سررسید"},
    "invoice_id": {"شماره فاکتور","شناسه فاکتور"},
    "snapshot_date": {"تاریخ ثبت","تاریخ گزارش"},
    "kind": {"نوع","نوع تراکنش"}, "basis":{"مبنا","مبنای ثبت"},
    "department":{"واحد","بخش"}, "metric":{"شاخص"}, "value":{"مقدار"},
}


def canonical(value):
    return " ".join(value.casefold().translate(str.maketrans({"ك":"ک","ي":"ی","_":" ","\u200c":" "})).split())


@router.post("/datasets/{dataset_id}/suggest-columns")
def suggest_columns(workspace_id: UUID,dataset_id: UUID,conn: DB,user: Actor,
                    file: Annotated[UploadFile, File()]) -> dict[str,list[str]]:
    membership(conn,workspace_id,user,writers)
    fields=dataset(conn,workspace_id,dataset_id).fields
    iterator=read_rows(file.file.read(),(file.filename or "").rsplit(".",1)[-1].lower())
    try:
        labels=next(iterator)
        if (not labels or len(labels)>100 or
                any(not isinstance(x,str) or not x.strip() or len(x)>150 for x in labels)
                or len(set(labels))!=len(labels)):
            raise ValueError("Invalid headers")
        return {f.key:[x for x in labels if canonical(x) in aliases.get(f.key,set())|{canonical(f.key)}]
                for f in fields}
    except (ValueError, StopIteration, OSError, csv.Error, InvalidFileException,
            DefusedXmlException, ParseError, BadZipFile, KeyError, IndexError, RuntimeError) as exc:
        raise HTTPException(422,"Cannot read unique headers") from exc
    finally:
        iterator.close()


@router.post("/datasets/{dataset_id}/imports")
def import_records(workspace_id: UUID, dataset_id: UUID, conn: DB, user: Actor,
                   file: Annotated[UploadFile, File()], mapping: Annotated[str, Form()]) -> ImportResult:
    membership(conn, workspace_id, user, writers)
    fields = dataset(conn, workspace_id, dataset_id).fields
    raw = file.file.read()
    filename = (file.filename or "").rsplit("/", 1)[-1].rsplit(chr(92), 1)[-1][:255]
    try:
        columns = json.loads(mapping)
        if not isinstance(columns, dict) or not all(isinstance(v, str) for v in columns.values()):
            raise ValueError("Expected column mapping object")
        if len(set(columns.values())) != len(columns) or columns.keys() - {f.key for f in fields}:
            raise ValueError("Mapping contains an unknown field")
        iterator = read_rows(raw, filename.rsplit(".", 1)[-1].lower())
        try:
            header = next(iterator)
            if (len(header) > 100 or len(set(header)) != len(header)
                    or any(name not in header for name in columns.values())):
                raise ValueError("Invalid column headers or mapping")
            rows = []
            for index, row in enumerate(iterator, 2):
                if index > 501 or len(row) > 100:
                    raise ValueError("Import exceeds row or column limit")
                rows.append(row)
        finally:
            iterator.close()
    except (ValueError, StopIteration, OSError, csv.Error, InvalidFileException,
            DefusedXmlException, ParseError, BadZipFile, KeyError, IndexError, RuntimeError) as exc:
        raise HTTPException(422, "Invalid import file or mapping") from exc
    indices = {key: header.index(column) for key, column in columns.items()}
    result = ImportResult(imported=0, errors=[])
    sha = hashlib.sha256(raw).hexdigest()
    for number, row in enumerate(rows, 2):
        try:
            data = {key: row[index] if index < len(row) else None for key, index in indices.items()}
            payload, fingerprint = normalized_json(fields, data, imported=True)
        except ValueError as exc:
            result.errors.append(ImportErrorItem(row=number, detail=str(exc)))
            continue
        inserted = insert_record(conn, workspace_id, dataset_id, payload, fingerprint,
                                 {"kind": "file", "filename": filename, "row": number, "sha256": sha})
        if inserted is None:
            result.errors.append(ImportErrorItem(row=number, detail="Duplicate record"))
            continue
        revision(conn, workspace_id, dataset_id, inserted, user, "imported")
        result.imported += 1
    audit(conn, workspace_id, user, "records.imported")
    return result
