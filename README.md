# business-intelligence-platform

FastAPI backend for managing business workspaces and producing evidence-based analytics.

```sh
uv sync --locked
uv run uvicorn app.main:app --no-access-log
uv run pytest
```

Local API documentation is available at `/docs` and the machine-readable contract
at `/openapi.json`. See [the roadmap](ROADMAP.md) and [test results](TEST_REPORT.md).

For database features, set `MIGRATION_DATABASE_URL` using the schema owner and
run `uv run alembic upgrade head`. Create a separate non-owner login with
`NOSUPERUSER NOBYPASSRLS`, then apply `scripts/grant-runtime.sql` as the owner
using `psql -v app_role=your_runtime_role`. Set `DATABASE_URL` to the runtime
connection. Set `TEST_DATABASE_URL` to a disposable migrated runtime database
for integration tests. Use verified TLS with hosted PostgreSQL. Email verification and recovery use an operator-controlled HTTPS relay or
SMTP with verified TLS. See [Phase 02 deployment](PHASE_02_DEPLOYMENT.md).

Review [release gates and deployment procedures](PRODUCTION_READINESS.md)
before using the Render Blueprint. A hosted database must be configured
separately. Local verification uses PostgreSQL 17 and synthetic records.

## Frontend

The responsive Persian RTL application lives in [frontend](frontend/README.md).
Its development server proxies the same FastAPI routes used by the generated
TypeScript contracts.
