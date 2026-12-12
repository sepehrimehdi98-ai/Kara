# Development report

## Phase 01

Created the FastAPI scaffold, environment settings, request controls, Python
lockfile, CI, operations endpoint, three API tests, and engineering documentation.
Selected uv for reproducible installs and kept the empty Kara checkout as the
independent repository. Verified lint and the API checks locally. The FastAPI
test client emitted a dependency deprecation warning. The next phase adds
PostgreSQL migrations, authentication and workspace authorization.

## Phase 02

Added PostgreSQL pooling and readiness, a migration and separate runtime grants,
registration/login, opaque revocable sessions, recovery, rate limiting, workspace
roles, invitations, membership removal and audit events. The database policy
adds a transaction-scoped tenant boundary. Eight checks passed locally including
five PostgreSQL integration tests on PostgreSQL 17 with a non-owner runtime role.
Recovery delivery was mocked. Neon and production webhook delivery remain
unverified. Next phase is Data Studio.

## Phase 03

Added typed schemas, record CRUD, canonical duplicate detection, paginated
search and exact filtering, optimistic concurrency, revision history, basic
templates, atomic bulk create, and CSV/XLSX imports with row-level provenance.
Verified twelve tests including nine PostgreSQL integration checks. Dataset
schema editing, arbitrary field sorting, bulk edits and staged import approval
remain open. Next phase is financial calculations and analytical queries.

## Phase 04

Added date-filtered grouped analytics with evidence references and an explicit
single-currency financial ledger contract. Decimal summaries distinguish actual,
budget and forecast values. Fourteen tests passed locally. Analytics currently
queries a single dataset; saved configurations, calculated expressions,
cross-dataset joins, FX conversion and chart-specific multi-axis contracts
remain open. Next phase is deterministic issue detection.

## Phase 05

Added persisted, idempotent findings for negative cash flow, revenue decline,
margin compression, customer concentration, and negative budget variance.
Findings retain metric inputs and versioned evidence. Operators can update issue
status and state changes are audited. Fifteen checks passed. Statistical outliers,
seasonality, expense and growth signals and immutable issue state history remain
open. Next phase is free-only AI orchestration.

## Phase 06

Added the synthetic AI analyst endpoint, current OpenRouter model discovery,
strict price parsing, bounded explicit free-model fallback, and validated
hypothesis responses. Eighteen tests passed locally, with three mocked AI
protocol tests. Live OpenRouter, business context, conversation storage,
streaming and caching remain open. Next phase is website discovery.

## Phase 07

Added disabled-by-default website discovery and a snapshot connector protocol.
Discovery checks exact HTTPS destinations, DNS results, pinned TLS, redirects,
robots policy and bounded responses. Twenty-five tests passed, including
simulated DNS and public website fixtures. Live web acquisition, authorized
connectors, durable sync runs and staged approval remain open. Next phase
adds executive reporting.

## Phase 08

Added versioned financial snapshots, history and PDF/XLSX exports. The XLSX
evidence sheet preserves record IDs and revisions. The report stays stable as
records change and requires no AI. Twenty-six checks passed. Scheduled runs,
operational KPIs, chart bundles, findings, and AI commentary remain open.
Next phase adds scoped read-only integration credentials.

## Phase 09

Added owner-issued, expiring and revocable read-only credentials scoped to a
single dataset. External access exposes dataset definitions and report
snapshots with audited reads. Twenty-seven tests passed. Real ChatGPT, ChatGPT
Work and MCP compatibility, OAuth, and additional read scopes remain open.
Next phase prepares the frontend contract.

## Phase 10

Generated OpenAPI and TypeScript contracts, added separate authentication
schemes and a correlated validation error contract. Added workspace details for
settings. The first validation test exercised an app without database settings
and received a dependency 503. Re-running on the migrated test database verified
the intended 422 and redaction behavior. Twenty-nine checks passed. Remaining
feature contracts follow the open roadmap items. Next phase is hardening.

## Phase 11

Added redacted unexpected-error handling, pool cleanup and hardening tests.
Thirty-two pytest tests and Ruff passed. PostgreSQL upgrade, downgrade to
base, and re-upgrade passed on a disposable database. A dependency audit first
hit the sandbox's read-only cache path. Redirecting the cache to a writable
location allowed the scan to complete with no known runtime dependency
vulnerabilities. Outage tests used simulated failures and the optimistic write
test ran with concurrent requests against PostgreSQL. Hosted load and production
security review remain open. Next phase prepares deployment artifacts.

## Phase 12

Prepared a Render Blueprint with manual deployment, locked runtime install,
bounded server concurrency, and a readiness probe. Documented separate Neon
roles, backup/restore, controlled migrations, monitoring and rollback. Restored a
custom-format dump of the synthetic local PostgreSQL database to a separate
database, reapplied restricted grants, and confirmed schema revision 0005 and ten
restored reports. An actual local HTTP process using the locked runtime-only
environment and restored database passed health, readiness, synthetic
registration and workspace create/read. The final regression run passed all 32
checks. Render, Neon, GitHub-hosted CI, and external assistant compatibility
remain unverified. The first implementation pass is ready for local development.
The release gates and incomplete feature scope are tracked in the roadmap.

## Local commit index

| Phase | Commit |
| --- | --- |
| 01 | `3b467d8` |
| 02 | `52946ad` |
| 03 | `dfaa787` |
| 04 | `ec6101c` |
| 05 | `eb918cf` |
| 06 | `c534117` |
| 07 | `fe0f14c` |
| 08 | `b3c5d1b` |
| 09 | `0bbec15` |
| 10 | `faa71a0` |
| 11 | `5e74ac5` |
| 12 | Commit titled Prepare Render deployment and verify local restore |

## Phase 02 follow-up: email ownership and hosting portability

The baseline passed 32 tests. Added one-time email ownership proof, a configurable
verification requirement for hosted access, and migration 0006. Accounts from
earlier versions can verify their existing address and must obtain a fresh
session afterwards. Render is the primary test target and uses an HTTPS relay.
The same runtime can use SMTP over verified TLS and any compatible PostgreSQL
server, including a self-managed environment. Updated the OpenAPI and TypeScript
contracts, runtime grants and deployment instructions.

The first verification test hit the actual shared-IP request budget. Splitting
the verification lifecycle and legacy-session scenarios allowed each to exercise
its intended behavior under the same production limiter. Ruff and all 40 tests
passed. A local Uvicorn process using production settings also passed verification
and recovery through an HTTPS relay fixture with certificate verification.
Migration 0006 preserved the pre-existing synthetic user and passed a downgrade
and re-upgrade in a disposable database. SMTP protocol calls were mocked.
Live hosted verification still needs the Render service, Neon test database,
and email relay settings. See [Phase 02 deployment](PHASE_02_DEPLOYMENT.md).

## Domain RAG pilot

Implemented independently scoped receivables and liquidity analysis,
PostgreSQL policy storage and full-text retrieval, evidence-backed deterministic
findings, and bounded OpenRouter action selection. The model can return
an unverified hypothesis for a weaker signal. Action codes, citation
relationships and supported domains are checked locally. External requests
remain off by default and send controlled labels only. The API and generated
contracts support a frontend pilot for these two domains.

All 49 PostgreSQL-backed regression checks passed. The local HTTP and migration
smoke tests passed. Live OpenRouter, Render and Neon remain unverified. Semantic
retrieval, organizational sub-dataset ACLs, the other RAG domains, durable AI
recommendation review history and background scheduling remain open.

## Policy and analyst chat refinement

Added full policy reads and repeat-safe PUT replacements with immutable revision
history. Added an English/Persian conversation API for the receivables and
liquidity pilot. It resolves supported questions locally, recalculates metrics
and comparisons, and returns reviewable source references. Conversation scope
and last intent persist under workspace and actor RLS. The frontend can retain
its visible transcript. All 54 tests passed, including a real local HTTP smoke
flow and a migration round trip. Hosted testing and general-purpose model
conversation remain outside this verified scope.

## Responsive frontend integration

Adapted the supplied Figma Make export as a Persian RTL React application,
preserving its dashboard, charts, navigation, dark/light themes and analyst
layout. Replaced static data and placeholder interactions with authorized API
calls for workspaces, financial and analytical charts, records/imports,
findings, analyst chat and policy citations, reports and integration access.
The private synthetic demo runs against its own local PostgreSQL database.
The production bundle uses the same-origin API contract. Codex Sites was
unavailable in this session. The showcase was verified in Cloud Chromium.
