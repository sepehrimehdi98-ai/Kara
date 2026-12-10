# API contracts

`GET /health` returns the process liveness status. FastAPI serves OpenAPI
at `/openapi.json`. Business routes use the `/api/v1` prefix.

Identity routes cover registration, login, session revocation, recovery and
reset under `/api/v1/auth`. Restricted routes use bearer tokens. Workspace
endpoints cover creation, discovery, invitations, member removal, and audit
history. `GET /ready` checks the database using application credentials.
