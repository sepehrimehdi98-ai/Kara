# business-intelligence-platform

FastAPI backend for managing business workspaces and producing evidence-based analytics.

```sh
uv sync --locked
uv run uvicorn app.main:app --no-access-log
uv run pytest
```

Local API documentation is available at `/docs` and the machine-readable contract
at `/openapi.json`. See [the roadmap](ROADMAP.md) and [test results](TEST_REPORT.md).
