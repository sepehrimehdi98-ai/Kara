"""Seed Kara's disposable local demo database through its public API."""

import calendar
import sys
from pathlib import Path
from uuid import uuid4

import httpx


def main():
    origin, token_file = sys.argv[1:]
    with httpx.Client(base_url=origin, trust_env=False, timeout=20) as client:
        def post(path, payload):
            return client.post(path, json=payload).raise_for_status().json()

        account = {"email": f"demo-{uuid4()}@kara.example", "password": str(uuid4())}
        token = post("/api/v1/auth/register", account)["token"]
        client.headers["Authorization"] = f"Bearer {token}"
        ws = post("/api/v1/workspaces", {"name": "فضای کاری فراز", "currency": "IRR", "timezone": "Asia/Tehran"})["id"]
        root = f"/api/v1/workspaces/{ws}"
        templates = {row["name"]: row for row in client.get(root + "/dataset-templates").raise_for_status().json()}

        def seed(template, name, rows):
            ds = post(root + "/datasets", templates[template] | {"name": name})["id"]
            post(f"{root}/datasets/{ds}/records/bulk", [{"data": row} for row in rows])
            return ds

        ledger = []
        for i, month in enumerate(range(6, 12)):
            for kind, millions in {
                "revenue": [725, 815, 760, 960, 1200, 1120][i],
                "cost_of_sales": [265, 290, 300, 330, 350, 420][i],
                "fixed_expense": [158, 163, 159, 170, 179, 197][i],
                "variable_expense": [98, 102, 110, 108, 139, 151][i],
                "cash_in": [680, 690, 710, 845, 995, 890][i],
                "cash_out": [430, 505, 550, 630, 801, 949][i],
            }.items():
                ledger.append({"date": f"2026-{month:02d}-{calendar.monthrange(2026, month)[1]}",
                               "kind": kind, "basis": "actual", "amount": str(millions * 1_000_000),
                               "currency": "IRR", "department": "فروش"})
        ledger.append({"date": "2026-11-30", "kind": "revenue", "basis": "budget",
                       "amount": "1300000000", "currency": "IRR", "department": "فروش"})
        db = seed("Financial transactions", "دفتر مالی ۱۴۰۵", ledger)
        invoices = seed("Receivables snapshot", "مطالبات مشتریان", [
            {"snapshot_date": "2026-11-30", "invoice_id": invoice, "due_date": due,
             "open_amount": amount, "currency": "IRR"}
            for invoice, due, amount in [("INV-101", "2026-11-10", "84000000"),
                                         ("INV-102", "2026-11-25", "35000000"),
                                         ("INV-103", "2026-12-10", "110000000")]
        ])
        seed("Liquidity forecast", "پیش‌بینی نقدینگی", [
            {"date": day, "kind": kind, "amount": amount, "currency": "IRR"}
            for day, kind, amount in [("2026-11-30", "opening_balance", "120000000"),
                                      ("2026-12-05", "cash_out", "160000000"),
                                      ("2026-12-12", "cash_in", "145000000")]
        ])
        post(root + "/rag/policies", {"dataset_id": invoices, "domain": "receivables", "topic": "collections",
                                     "title": "رویه پیگیری مطالبات", "body": "ابتدا تحویل سفارش و وضعیت پرداخت را بررسی کنید. سپس مسئول وصول فاکتور معوق را پیگیری می‌کند.",
                                     "effective_from": "2026-01-01"})
        params = {"dataset_id": db, "start": "2026-11-01", "end": "2026-11-30", "currency": "IRR",
                  "prior_start": "2026-10-01", "prior_end": "2026-10-31"}
        post(root + "/issues/detect", params)
        post(root + "/reports", params)
        output = Path(token_file)
        output.touch(mode=0o600, exist_ok=False)
        output.write_text(token)


if __name__ == "__main__":
    main()
