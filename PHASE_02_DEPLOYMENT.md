# Phase 02 test deployment

Render is the primary test target. Use a dedicated test database and synthetic
accounts. Neon is the default PostgreSQL provider on Render. A self-managed
PostgreSQL server is also supported through the same SQLAlchemy and Alembic
configuration. Keep each environment's database, credentials and allowlists
separate.

| Setting | Render test | Alternate hosting, including self-managed infrastructure in Iran |
| --- | --- | --- |
| API runtime | Render Blueprint, deployment triggered manually | Python 3.12 and Uvicorn behind a TLS reverse proxy, using the same dependency lock |
| `MIGRATION_DATABASE_URL` | Direct Neon connection in the operator's migration environment | Direct PostgreSQL connection in the operator's migration environment |
| `DATABASE_URL` | Dedicated Neon runtime role with `sslmode=verify-full` | Dedicated PostgreSQL runtime role, using verified TLS for network connections |
| `REQUIRE_VERIFIED_EMAIL` | `true` | `true` for hosted tests |
| Email | `RECOVERY_WEBHOOK_URL` and `IDENTITY_WEBHOOK_TOKEN` for an HTTPS relay | HTTPS relay or provider-neutral SMTP using `SMTP_HOST`, `SMTP_SENDER`, `SMTP_PORT`, and `SMTP_SECURITY` |
| Trust | Platform CA store and libpq TLS options | Set `sslrootcert` in the PostgreSQL URL or `SMTP_CA_FILE` for an operator-provided CA |
| Optional services | Enable only after separate validation | Keep optional AI and acquisition features disabled if their endpoints are unavailable |

SMTP supports `starttls` (commonly port 587) and `implicit` TLS (commonly
465). Configure both `SMTP_USERNAME` and `SMTP_PASSWORD` for authenticated
relays. Use HTTPS delivery on Render to avoid requiring outbound SMTP.
Use an operator-approved package mirror or a prebuilt offline wheel archive
where public package access is unavailable. Check network access and service
availability with the selected infrastructure before relying on it.

## Verify the target

1. From the release revision, run `uv run alembic upgrade head` using the
   migration URL, then apply `scripts/grant-runtime.sql` as the schema owner.
2. With the runtime URL in the operator environment, run
   `uv run python -m scripts.check_database --require-tls`.
3. Configure the runtime with `ENVIRONMENT=production`, explicit CORS origins
   if needed, and the target's email settings. On a self-managed host run
   `uv sync --locked --no-dev` and
   `.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 3000 --no-access-log --limit-concurrency 32`.
   Point the HTTPS reverse proxy at that listener and trust forwarded client
   IPs only from the actual proxy.
4. Trigger the authorized Render test deployment when a Git source and test
   credentials are configured. Check `GET /health` and `GET /ready`, then use a
   synthetic inbox to verify registration, email ownership, login, recovery,
   session revocation and rejection of an unrelated workspace ID.

The webhook accepts JSON with `email` and `token`. Verification adds
`purpose: "verify_email"`; the existing two-field payload represents password
recovery. Authenticate the relay using the configured bearer token. Relay
responses and logs should omit one-time code values.
