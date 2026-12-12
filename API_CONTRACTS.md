# API contracts

`GET /health` returns the process liveness status. FastAPI serves OpenAPI
at `/openapi.json`. Business routes use the `/api/v1` prefix.

Identity routes cover registration, login, session revocation, recovery and
reset under `/api/v1/auth`. Restricted routes use bearer tokens. Workspace
endpoints cover creation, discovery, invitations, member removal, and audit
history. `GET /ready` checks the database using application credentials.

Data Studio adds dataset templates, dataset creation and discovery, single and
atomic bulk record creation, filtered record paging, optimistic record writes,
revision history, and multipart CSV/XLSX imports. Money should be sent as decimal
strings. Import responses include the count persisted and row-level errors.

`POST /analytics/query` and `POST /financial/summary` are workspace-relative.
Date ranges are inclusive. Financial records use positive amounts and explicit
transaction kinds to indicate direction, including separate cash movements.
Money and ratio values serialize as decimal strings. Evidence references a
specific record revision. The analytical scan limit is 5,000 rows per period.

## Frontend integration

The generated `contracts/openapi.json` and `contracts/api.d.ts` artifacts
describe the current backend. Regenerate them with:

```sh
uv run python -m scripts.export_openapi
npx --yes openapi-typescript@7.10.1 contracts/openapi.json -o contracts/api.d.ts
```

| Future page | Workspace-relative API |
| --- | --- |
| Executive Overview | `/financial/summary`, `/issues`, `/reports` |
| Data Studio | `/dataset-templates`, `/datasets`, records and imports |
| Financial Intelligence | `/financial/summary` |
| Analytics Studio | `/analytics/query` |
| Intelligence Center | `/issues`, `/issues/detect` |
| AI Analyst | `/ai/status`, `/ai/sample` |
| Data Sources | Dataset imports |
| Website Intelligence | `/sources/website-discovery` |
| Reports | `/reports`, individual reports and exports |
| Integrations | `/integrations/keys`, `/integrations/access` |
| Authentication | `/api/v1/auth/*` |
| Workspace Settings | Workspace details, invitations, members and audit |

Error responses contain a message and correlation identifier. Validation errors
include machine-readable field locations and codes. Decimal values in responses
are strings. The table covers implemented API surfaces. The roadmap tracks
future workflows and richer contracts.

With email verification required, registration returns HTTP 201 and
`verification_required: true`. Request a code through
`POST /api/v1/auth/email-verification/request`, then submit it through
`POST /api/v1/auth/email-verification/confirm`. The latter returns 204 and
requires a fresh login. Codes expire in 20 minutes and can be used once.

## Receivables and liquidity pilot

All paths below are workspace-relative. Use the Receivables snapshot or
Liquidity forecast dataset template to create the selected dataset.

| Method and path | Contract |
| --- | --- |
| `POST /rag/analyze` | Owner, administrator or analyst supplies dataset ID, domain, ISO snapshot date and currency. Liquidity additionally requires a forecast end within 90 days. Optional threshold, policy search and owner-only external AI opt-in are accepted. |
| `GET /rag/policies` | Owner or administrator lists policy versions and revocation timestamps for a single dataset and domain using offset/limit. Each new immutable policy is assigned a new ID. |
| `POST /rag/policies` | Owner or administrator registers a policy excerpt source and its effective date window. |
| `DELETE /rag/policies/{policy_id}` | Owner or administrator revokes a policy from future retrieval. |

Receivables use one outstanding amount per invoice as of the snapshot date.
Payments on that date are reflected in the imported open amount. An invoice
due on the snapshot date is excluded from overdue totals. Liquidity uses one
opening balance on the snapshot date and daily planned inflows and outflows
through the requested end date. Daily closing balances determine the minimum.
The source is explicitly a forecast. A threshold of zero warns on positive
overdue amounts or negative projected cash.

An analysis returns typed states, metrics as decimal strings, record revisions,
local policy excerpts, an optional persisted issue, and a corrective action.
`ai_hypothesis` remains unverified even when present alongside a confirmed issue.
A hypothesis can also be returned for a weaker signal with no verified issue.
