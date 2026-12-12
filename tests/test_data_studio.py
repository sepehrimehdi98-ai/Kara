import io
import json

import pytest
from openpyxl import Workbook


@pytest.fixture
def dataset_api(client, register_user):
    _, headers = register_user()
    ws = client.post("/api/v1/workspaces", headers=headers, json={"name": "Finance"}).json()["id"]
    root = f"/api/v1/workspaces/{ws}/datasets"
    dataset = client.post(root, headers=headers, json={"name": "Ledger", "fields": [
        {"key": "amount", "type": "currency"},
        {"key": "date", "type": "date"},
    ]})
    assert dataset.status_code == 201, dataset.text
    return f"{root}/{dataset.json()['id']}", headers


def test_record_edit_conflict_revision_and_soft_delete(client, dataset_api, register_user):
    root, headers = dataset_api
    records = root + "/records"
    payload = {"data": {"amount": "9007199254740993.25", "date": "2026-03-10"}}
    created = client.post(records, headers=headers, json=payload)
    assert created.status_code == 201, created.text
    assert created.json()["data"] == payload["data"]
    record = records + "/" + created.json()["id"]
    _, outsider = register_user()
    assert client.get(records, headers=outsider).status_code == 404
    assert client.post(records, headers=headers, json=payload).status_code == 409
    updated = {"version": 1, "data": payload["data"] | {"amount": "11.20"}}
    response = client.patch(record, headers=headers, json=updated)
    assert response.status_code == 200, response.text
    assert response.json()["version"] == 2
    assert client.patch(record, headers=headers, json=updated).status_code == 409
    assert client.get(records, headers=headers, params={"field": "amount", "value": "11.2"}).json()["items"]
    assert client.delete(record, headers=headers, params={"version": 2}).status_code == 204
    assert client.get(records, headers=headers).json()["items"] == []
    history = client.get(record + "/revisions", headers=headers).json()
    assert [row["operation"] for row in history] == ["created", "updated", "deleted"]


def test_bulk_rolls_back_invalid_batch(client, dataset_api):
    root, headers = dataset_api
    records = root + "/records"
    response = client.post(records + "/bulk", headers=headers, json=[
        {"data": {"amount": "10", "date": "2025-01-01"}},
        {"data": {"amount": "bad", "date": "2025-01-01"}},
    ])
    assert response.status_code == 422, response.text
    assert client.get(records, headers=headers).json()["items"] == []


@pytest.mark.parametrize("suffix", ["csv", "xlsx"])
def test_import_provenance_duplicate_and_row_errors(client, dataset_api, suffix):
    root, headers = dataset_api
    rows = [("Value", "Day"), ("15.25", "2026-01-01"),
            ("15.250", "2026-01-01"), ("invalid", "2026-01-01")]
    if suffix == "csv":
        raw = "\n".join(",".join(row) for row in rows).encode()
    else:
        workbook = Workbook()
        for row in rows:
            workbook.active.append(row)
        file = io.BytesIO()
        workbook.save(file)
        raw = file.getvalue()
    response = client.post(root + "/imports", headers=headers,
                           files={"file": (f"ledger.{suffix}", raw)},
                           data={"mapping": json.dumps({"amount": "Value", "date": "Day"})})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["imported"] == 1
    assert [e["row"] for e in result["errors"]] == [3, 4]
    item = client.get(root + "/records", headers=headers).json()["items"][0]
    assert item["source"]["row"] == 2
    assert item["source"]["filename"] == f"ledger.{suffix}"
    assert len(item["source"]["sha256"]) == 64


def test_suggest_headers_does_not_import(client, dataset_api):
    url,h=dataset_api
    response=client.post(url+"/suggest-columns", headers=h, files={"file":("a.csv","تاريخ,مبلغ,amount\n2026-01-01,3,4".encode())})
    assert response.json()=={"amount":["مبلغ","amount"],"date":["تاريخ"]}
    assert client.get(url+"/records",headers=h).json()["items"]==[]
    wb=Workbook()
    wb.active.append(["date","amount"])
    wb.active.append(["2026-01-01","=1+2"])
    stream=io.BytesIO()
    wb.save(stream)
    r=client.post(url+"/imports",headers=h,files={"file":("a.xlsx",stream.getvalue())},
                  data={"mapping":json.dumps({"date":"date","amount":"amount"})})
    assert r.status_code==422
