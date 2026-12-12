# Kara frontend

This Persian RTL interface adapts the supplied Figma Make export. The dashboard,
record editor, reporting, and analyst chat load through the versioned FastAPI
routes. API response types are generated in the repository's `contracts` folder.

## Local development

Start the migrated backend with the runtime database role and bind it on
`127.0.0.1:3101`. Then run these commands from `frontend/`.

```sh
pnpm install --frozen-lockfile
pnpm typecheck
pnpm dev --host 127.0.0.1 --port 3000 --strictPort
```

Vite proxies `/api`, `/ready`, and `/health` to the backend. Set
`KARA_API_ORIGIN` for a different development or preview origin. The production
build is `frontend/dist` after `pnpm build`. Serve that directory and the
FastAPI routes from the same origin. The application uses hash navigation for
the workspace sections.

## Synthetic showcase

Use a separate disposable PostgreSQL database and keep external AI, website
discovery, and real data out of this deployment. After migration and runtime
grants, start the backend, then run from the project root:

```sh
uv run python -m scripts.seed_showcase http://127.0.0.1:3101 /tmp/kara-showcase-session
```

The script creates a synthetic workspace, ledger, receivables, liquidity
forecast, policy, findings and report through the API. For a private local
showcase, supply the one-time file's contents as `KARA_DEMO_SESSION` to the
Vite dev process. The session expires after twelve hours. The demo bootstrap
runs only in the dev server and uses a shared synthetic session. Never configure
this mode for a real workspace or expose it publicly.

The chat replies locally with backend metrics and citations. External
suggestions require configured OpenRouter credentials, explicit workspace-owner
action, and backend opt-in. The showcase uses the local chat path.
