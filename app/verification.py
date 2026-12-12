"""Cross-check chat metrics against cited, tenant-scoped revisions using SQL."""

from decimal import localcontext

from fastapi import HTTPException

from app.database import query


def check_snapshot(conn, ws, req, refs, metrics):
    if not refs or not metrics:
        return False
    date_field = "date" if req.domain == "liquidity" else "snapshot_date"
    source = """
        WITH source AS (
          SELECT id,version,data FROM records WHERE workspace_id=:ws AND dataset_id=:ds
          AND deleted_at IS NULL AND data->>:field BETWEEN :start AND :end
        ), proof AS (
          SELECT array_agg(id ORDER BY id) ids, array_agg(version ORDER BY id) versions,
                 bool_and((data->>'currency') IS NOT DISTINCT FROM :unit) units FROM source
        )
    """
    if req.domain == "receivables":
        sql = """
          , invoices AS (
            SELECT (data->>'open_amount')::numeric amount, data->>'due_date' < :start late FROM source
          )
          SELECT proof.*, totals.* FROM proof CROSS JOIN (
            SELECT sum(amount) open_amount,coalesce(sum(amount) FILTER (WHERE late),0) overdue_amount,
                   count(*) FILTER (WHERE late AND amount>0) overdue_count FROM invoices
          ) totals
        """
    else:
        sql = """
          , daily AS (
            SELECT data->>'date' AS event_day,
              sum((data->>'amount')::numeric * CASE WHEN data->>'kind'='cash_out' THEN -1 ELSE 1 END) delta
            FROM source GROUP BY 1
          ), balances AS (SELECT event_day,sum(delta) OVER (ORDER BY event_day) balance FROM daily)
          SELECT proof.*, totals.* FROM proof CROSS JOIN (
            SELECT min(balance) minimum_projected_cash,
                   max(balance) FILTER (WHERE event_day=:start) opening_balance,
                   (SELECT balance FROM balances ORDER BY event_day DESC LIMIT 1) projected_end_balance
            FROM balances
          ) totals
        """
    row = dict(
        query(
            conn,
            source + sql,
            ws=ws,
            ds=req.dataset_id,
            field=date_field,
            start=req.as_of.isoformat(),
            end=(req.forecast_end or req.as_of).isoformat(),
            unit=req.currency,
        )
        .mappings()
        .one()
    )
    if not row.pop("units"):
        return False
    actual = list(zip(row.pop("ids"), row.pop("versions"), strict=True))
    expected = sorted((ref.record_id, ref.version) for ref in refs)
    if "threshold" in metrics:
        row["threshold"] = req.threshold
    return expected == actual and row == metrics


def verify(conn, ws, reply):
    if reply.status != "answered":
        return
    context = reply.context
    valid = True
    if reply.intent == "policies":
        valid = bool(reply.policies)
    else:
        valid = check_snapshot(conn, ws, context, reply.evidence, reply.metrics)
    if reply.intent == "comparison":
        with localcontext(prec=50):
            valid = (
                valid
                and check_snapshot(
                    conn,
                    ws,
                    context.baseline(),
                    reply.baseline_evidence,
                    reply.baseline_metrics,
                )
                and reply.changes
                == {k: v - reply.baseline_metrics[k] for k, v in reply.metrics.items()}
            )
    if reply.policies:
        ids = [p.id for p in reply.policies]
        count = query(
            conn,
            """
            SELECT count(*) FROM rag_policies WHERE workspace_id=:ws AND dataset_id=:ds
            AND id=ANY(:ids) AND domain=:domain AND revoked_at IS NULL AND superseded_at IS NULL
            AND effective_from<=:day AND (effective_until IS NULL OR effective_until>=:day)
        """,
            ws=ws,
            ds=context.dataset_id,
            domain=context.domain,
            ids=ids,
            day=context.as_of,
        ).scalar_one()
        valid = valid and count == len(ids)
    if not valid:
        raise HTTPException(
            409, "Evidence changed or verification failed. Refresh and retry."
        )
