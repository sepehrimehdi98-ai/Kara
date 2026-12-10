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
