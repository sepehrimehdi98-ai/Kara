# Kara

Kara is a business intelligence workspace for importing business data,
monitoring financial performance, and investigating findings with source
evidence. The internal project identifier is `business-intelligence-platform`.

The responsive Persian RTL interface provides dashboards, data imports and
record edits, financial and analytical charts, finding management, analyst
chat, and PDF and Excel reports. The current analyst pilot answers questions
about receivables and liquidity using authorized records and policy revisions.
It calculates financial metrics in application code and cites the underlying
evidence. Optional OpenRouter suggestions use verified free models and are
separate from confirmed findings.

## Repository structure

| Path | Responsibility |
| --- | --- |
| [app/main.py](app/main.py) | FastAPI application, route registration, request controls and readiness |
| [app/identity.py](app/identity.py), [app/database.py](app/database.py) | Authentication, workspace roles, PostgreSQL transactions and tenant scope |
| [app/data_studio.py](app/data_studio.py) | Dataset schemas, record writes and revisions, CSV and XLSX import |
| [app/analytics.py](app/analytics.py), [app/intelligence.py](app/intelligence.py) | Decimal-based financial calculations, analytical grouping and persisted findings |
| [app/rag.py](app/rag.py), [app/rag_chat.py](app/rag_chat.py), [app/rag_policies.py](app/rag_policies.py), [app/ai.py](app/ai.py) | Scoped retrieval, policy revisions, analyst conversations and optional model selection |
| [app/reports.py](app/reports.py), [app/acquisition.py](app/acquisition.py), [app/integrations.py](app/integrations.py) | Versioned exports, public website discovery and revocable read-only access |
| [frontend/](frontend/) | React, TypeScript and Vite interface adapted from the supplied design |
| [contracts/](contracts/) | Generated OpenAPI and TypeScript contracts shared with frontend code |
| [migrations/](migrations/), [scripts/](scripts/) | Alembic migrations, restricted runtime grants, database verification and synthetic demo setup |
| [tests/](tests/), [.github/workflows/ci.yml](.github/workflows/ci.yml) | Python unit and integration tests, PostgreSQL checks and dependency audit |

The frontend calls the versioned FastAPI routes. The API checks workspace
membership and sets the PostgreSQL tenant scope for each transaction.
Calculations reference record revisions, which the analyst and reports can
cite. Policy retrieval adds context while the backend retains control of
permissions, numerical values, and verified findings.

## Run locally

Use Python 3.12, uv, Node.js and pnpm. Initialize a disposable PostgreSQL
database. Set `MIGRATION_DATABASE_URL` using the schema owner and run the
migration. Create a separate runtime login with `NOSUPERUSER NOBYPASSRLS`.
Apply [runtime grants](scripts/grant-runtime.sql) using the schema owner and
`psql -v app_role=your_runtime_role`. Set `DATABASE_URL` to the restricted
runtime connection.

```sh
uv sync --locked
uv run alembic upgrade head
uv run uvicorn app.main:app --host 127.0.0.1 --port 3101 --no-access-log
```

In a second terminal:

```sh
cd frontend
pnpm install --frozen-lockfile
pnpm dev --host 127.0.0.1 --port 3000 --strictPort
```

The Vite server proxies API requests to FastAPI on port 3101. API documentation
is available from the backend at `/docs` and `/openapi.json`. See the
[frontend guide](frontend/README.md) for a synthetic showcase and production
build instructions.

## Verification and release

- Backend and database checks use `uv run ruff check .` and `uv run pytest`.
  Set `TEST_DATABASE_URL` to a migrated disposable database with restricted
  runtime grants to exercise PostgreSQL.
- Frontend checks use `pnpm typecheck` and `pnpm build` from `frontend/`.
- [Test results](TEST_REPORT.md) record the local PostgreSQL and browser
  verification. [Release gates](PRODUCTION_READINESS.md) and the
  [Render and Neon runbook](PHASE_02_DEPLOYMENT.md) cover hosted verification.
- [Roadmap](ROADMAP.md) tracks remaining work. Live hosted AI, deployment,
  and direct Iranian bank statement ingestion remain open.

| Reference | Contents |
| --- | --- |
| [Architecture](ARCHITECTURE.md) and [database schema](DATABASE_SCHEMA.md) | Component roles, tenant boundaries and migration history |
| [API reference](API_CONTRACTS.md) and [RAG design](AI_RAG_DESIGN.md) | Integration contracts, analyst scope and evidence rules |
| [Security report](SECURITY_REPORT.md) and [development report](DEVELOPMENT_REPORT.md) | Verification history, architectural decisions and known limitations |
