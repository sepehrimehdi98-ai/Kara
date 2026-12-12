from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.patterns import describe, forecast
from app.profiles import Mapping
from app.rag_chat import resolve_intent


@pytest.mark.parametrize(
    "phrase,expected",
    [
        ("مطالبات معوق", "summary"),
        ("كسري نقدينگي", "risk"),
        ("receivables trend", "comparison"),
        ("چه کار کنم؟", "next_steps"),
        ("رویه", "policies"),
        ("increase salaries", None),
        ("forecast", "summary"),
        ("تغییر دوره قبل", "comparison"),
        ("cash shortfall", "risk"),
    ],
)
def test_intent_examples(phrase, expected):
    assert resolve_intent(phrase, None) == expected


def test_history_and_safe_predictions():
    m = Mapping(day="day", measure="x", related="y", entity="customer", unit="count")
    months = [f"2026-{i:02}" for i in range(1, 10)]
    rows = [
        SimpleNamespace(
            data=dict(day=month + "-01", x=str(v), y=str(v * 2), customer="A")
        )
        for month, v in zip(months, [1, 2, 3, 4, 5, 6, 7, 8, 90], strict=True)
    ]
    s = describe(rows, m, months)
    assert s["outlier"] and s["pearson"] == 1 and s["hhi"] == s["retention"] == 1
    assert describe(rows[1:], m, months)["status"] == "insufficient"
    assert "next_month_estimate" not in forecast([Decimal(1)] * 12)
    assert forecast([Decimal(1), Decimal(2)] * 6)["next_month_estimate"] > 1


def test_profiles(client, register_user):
    _, owner = register_user()
    acct, viewer = register_user()

    def workspace(h):
        ws = client.post("/api/v1/workspaces", headers=h, json={"name": "Test"}).json()[
            "id"
        ]
        return "/api/v1/workspaces/" + ws

    root = workspace(owner)
    other = workspace(viewer)
    ds = client.post(
        root + "/datasets",
        headers=owner,
        json={
            "name": "Events",
            "fields": [
                {"key": "day", "type": "date"},
                {"key": "orders", "type": "numeric"},
                {"key": "buyer", "type": "text"},
            ],
        },
    ).json()["id"]
    path = "/datasets/" + ds
    url = root + path
    approval = {
        "version": 0,
        "mapping": {
            "day": "day",
            "measure": "orders",
            "entity": "buyer",
            "unit": "count",
        },
    }

    def put(data, h=owner):
        return client.put(url + "/profile", headers=h, json=data)

    assert client.get(other + path + "/profile", headers=viewer).status_code == 404
    assert client.get(root + "/operations", headers=viewer).status_code == 404
    invite = client.post(
        root + "/invitations",
        headers=owner,
        json={"role": "viewer", "email": acct["email"]},
    ).json()
    assert (
        client.post(
            root + "/invitations/accept", headers=viewer, json=invite
        ).status_code
        == 204
    )
    assert put(approval, viewer).status_code == 403
    assert client.get(root + "/operations", headers=viewer).status_code == 403
    assert (
        put(
            approval | {"mapping": approval["mapping"] | {"measure": "buyer"}}
        ).status_code
        == 422
    )
    assert put(approval).json()["version"] == 1
    assert put(approval).status_code == 409
    window = {"version": 1, "start": "2026-01-01", "end": "2026-03-31"}

    def run(w=window):
        return client.post(url + "/patterns", headers=viewer, json=w)

    assert run().json()["statistics"]["status"] == "insufficient"
    assert run(window | {"end": "2026-03-02"}).status_code == 422
    raw = str(uuid4())
    rows = [
        {"data": {"day": f"2026-0{i}-01", "orders": i, "buyer": raw}}
        for i in range(1, 4)
    ]
    assert client.post(url + "/records/bulk", headers=owner, json=rows).is_success
    result = run()
    assert raw not in result.text
    value = result.json()
    assert value["statistics"]["last_change"] == "1" and len(value["records"]) == 3
    assert client.get(root + "/operations", headers=owner).json()["supported"] == 1
    assert put({"mapping": None, "version": 1}).json()["version"] == 2
    assert run().status_code == 409


@pytest.mark.parametrize(
    "sector,measure,volume",
    [
        ("retail", "orders", 19),
        ("wholesale", "cases", 74),
        ("education", "registrations", 51),
        ("manufacturing", "units", 134),
        ("software", "signups", 41),
        ("ecommerce", "returns", 13),
        ("services", "visits", 35),
        ("restaurant", "covers", 11),
    ],
)
def test_sector_history(sector, measure, volume):
    months = [
        f"{year}-{month:02}" for year in range(2023, 2026) for month in range(1, 13)
    ]
    mapping = Mapping(day="day", measure=measure, unit="count", entity="group")
    rows = [
        SimpleNamespace(
            data={"day": m + "-01", measure: str(volume + i % 12), "group": sector}
        )
        for i, m in enumerate(months)
    ]
    stats = describe(rows, mapping, months)
    assert stats["annual_lag_correlation"] == 1 and stats["last_change"] == 1
    assert describe(rows[1:], mapping, months)["status"] == "insufficient"
