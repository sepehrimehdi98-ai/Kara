from decimal import Decimal

import pytest


@pytest.fixture
def financial_api(client, register_user):
    _, headers = register_user()
    ws = client.post("/api/v1/workspaces", headers=headers, json={"name": "Finance"}).json()["id"]
    root = f"/api/v1/workspaces/{ws}"
    template = client.get(root + "/dataset-templates", headers=headers).json()[0]
    dataset = client.post(root + "/datasets", headers=headers, json=template).json()["id"]
    return root, headers, dataset


def add_rows(client, root, headers, dataset, rows):
    response = client.post(f"{root}/datasets/{dataset}/records/bulk", headers=headers, json=[
        {"data": {"date": day, "amount": amount, "kind": kind, "department": "Retail",
                  "currency": currency, "basis": basis}}
        for day, amount, kind, currency, basis in rows
    ])
    assert response.status_code == 201, response.text


def test_financial_calculation_and_evidence(client, financial_api):
    root, headers, dataset = financial_api
    add_rows(client, root, headers, dataset, [
        ("2026-02-01", "100.25", "revenue", "USD", "actual"),
        ("2026-02-02", "20.15", "cost_of_sales", "USD", "actual"),
        ("2026-02-03", "30.1", "fixed_expense", "USD", "actual"),
        ("2026-02-04", "9", "cash_out", "USD", "actual"),
        ("2026-02-07", "40", "revenue", "USD", "budget"),
        ("2026-01-02", "80.20", "revenue", "USD", "actual"),
    ])
    request = {"dataset_id": dataset, "start": "2026-02-01", "end": "2026-02-28",
               "prior_start": "2026-01-01", "prior_end": "2026-01-31", "currency": "USD"}
    response = client.post(root + "/financial/summary", headers=headers, json=request)
    assert response.status_code == 200, response.text
    result = response.json()
    assert Decimal(result["actual"]["gross_profit"]) == Decimal("80.10")
    assert Decimal(result["actual"]["departmental_profit"]["Retail"]) == Decimal("50.00")
    assert Decimal(result["actual"]["cash_flow"]) == -9
    assert Decimal(result["budget_profit_variance"]) == 10
    assert Decimal(result["revenue_growth"]) == Decimal("0.25")
    assert len(result["actual"]["evidence"]) == 4
    add_rows(client, root, headers, dataset, [("2026-02-08", "1", "revenue", "EUR", "actual")])
    assert client.post(root + "/financial/summary", headers=headers, json=request).status_code == 422


def test_analytics_grouping_time_buckets_and_source_revisions(client, financial_api):
    root, headers, dataset = financial_api
    add_rows(client, root, headers, dataset, [
        ("2026-02-01", "10", "revenue", "USD", "actual"),
        ("2026-02-02", "15", "revenue", "USD", "actual"),
        ("2026-03-01", "4", "revenue", "USD", "actual"),
    ])
    response = client.post(root + "/analytics/query", headers=headers, json={
        "dataset_id": dataset, "start": "2026-02-01", "end": "2026-03-31",
        "dimension": "date", "granularity": "month", "chart": "line",
    })
    assert response.status_code == 200, response.text
    assert [(p["dimension"], Decimal(p["value"]), len(p["evidence"])) for p in response.json()["points"]] == [
        ("2026-02", 2, 2), ("2026-03", 1, 1),
    ]


def test_detection_is_idempotent_and_issue_status_is_workspace_scoped(client, financial_api, register_user):
    root, headers, dataset = financial_api
    add_rows(client, root, headers, dataset, [
        ("2026-02-01", "5", "cash_out", "USD", "actual"),
        ("2026-02-01", "10", "revenue", "USD", "actual"),
        ("2026-01-01", "20", "revenue", "USD", "actual"),
    ])
    request = {"dataset_id": dataset, "start": "2026-02-01", "end": "2026-02-28",
               "prior_start": "2026-01-01", "prior_end": "2026-01-31", "currency": "USD"}
    response = client.post(root + "/issues/detect", headers=headers, json=request)
    assert response.status_code == 200, response.text
    items = response.json()
    assert {issue["finding"]["code"] for issue in items} == {"negative_cash_flow", "revenue_decline"}
    route = root + "/issues/" + items[0]["id"]
    _, outsider = register_user()
    assert client.patch(route, headers=outsider, json={"status": "resolved"}).status_code == 404
    assert client.patch(route, headers=headers, json={"status": "resolved"}).json()["status"] == "resolved"
    rerun = client.post(root + "/issues/detect", headers=headers, json=request).json()
    assert [issue["id"] for issue in rerun] == [issue["id"] for issue in items]
    assert rerun[0]["status"] == "resolved"


def test_versioned_report_exports_are_stable(client, financial_api, register_user):
    import io

    from openpyxl import load_workbook

    root, headers, dataset = financial_api
    add_rows(client, root, headers, dataset, [("2026-02-01", "5.25", "revenue", "USD", "actual")])
    request = {"dataset_id": dataset, "start": "2026-02-01", "end": "2026-02-28", "currency": "USD"}
    response = client.post(root + "/reports", headers=headers, json=request)
    assert response.status_code == 201, response.text
    report = response.json()
    add_rows(client, root, headers, dataset, [("2026-02-02", "20", "revenue", "USD", "actual")])
    second = client.post(root + "/reports", headers=headers, json=request).json()
    assert second["version"] == 2
    path = root + "/reports/" + report["id"]
    assert client.get(path, headers=headers).json()["snapshot"]["actual"]["revenue"] == "5.25"
    assert client.get(path + "/export?format=pdf", headers=headers).content.startswith(b"%PDF")
    xlsx = client.get(path + "/export?format=xlsx", headers=headers)
    book = load_workbook(io.BytesIO(xlsx.content))
    assert book["Financial summary"]["B4"].value == "5.25"
    assert book["Evidence"].max_row == 2
    _, outsider = register_user()
    assert client.get(path, headers=outsider).status_code == 404


def test_scoped_read_only_integration_credentials(client, financial_api):
    root, owner, dataset = financial_api
    key_root = root + "/integrations"
    response = client.post(key_root + "/keys", headers=owner, json={"dataset_id": dataset, "label": "Assistant"})
    assert response.status_code == 201, response.text
    key = response.json()
    headers = {"Authorization": f"Bearer {key['token']}"}
    assert client.get(key_root + "/access/dataset", headers=headers).json()["id"] == dataset
    assert client.post(root + "/datasets", headers=headers, json={"name": "Unauthorized", "fields": [
        {"key": "amount", "type": "currency"},
    ]}).status_code == 401
    events = client.get(key_root + f"/keys/{key['id']}/events", headers=owner).json()
    assert [event["action"] for event in events] == ["dataset.read"]
    assert client.delete(key_root + f"/keys/{key['id']}", headers=owner).status_code == 204
    assert client.get(key_root + "/access/dataset", headers=headers).status_code == 401
