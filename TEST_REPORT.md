# Test report

Phase 01 local verification passed Ruff and three pytest API checks for health,
response headers, request size, and CORS. GitHub Actions and hosted infrastructure
were outside this run.

Phase 02 local verification passed Ruff and eight pytest checks including five
against Docker PostgreSQL 17. Recovery delivery used a mocked HTTP call. Tests
covered session revocation, tenant policy and pool reset, role checks,
invitation reuse, member revocation, and auth throttling.

Phase 03 passed Ruff and twelve pytest checks, including CSV and XLSX import
validation, deduplication, record revision/conflict handling, tenant checks,
and transaction rollback on a failing bulk request.

Phase 04 passed Ruff and fourteen pytest checks. The added PostgreSQL tests
verified financial accuracy, currency rejection, date grouping, and evidence
references tied to record revisions.

Phase 05 passed Ruff and fifteen pytest checks. The new PostgreSQL check verified
deterministic signals, status updates, cross-workspace denial, and idempotent
redetection without resetting issue state.

Phase 06 passed Ruff and eighteen pytest checks. Three mocked HTTP tests
verified zero-price selection, rejection of paid or incomplete metadata,
429 fallback, evidence validation and no inference when discovery fails.

Phase 07 passed Ruff and twenty-five pytest checks. Seven local acquisition
checks covered private and special-use DNS rejection, HTTPS URL validation,
robots restrictions and public platform hints. No live website was requested.

Phase 08 passed Ruff and twenty-six pytest checks. The reporting check verified
snapshot versioning, isolation, PDF output and workbook contents.

Phase 09 passed Ruff and twenty-seven pytest checks. The integration test
verified read permission, write denial, audit recording and revocation.

Phase 10 passed Ruff and twenty-nine pytest checks. The OpenAPI artifact matched
the running application and the PostgreSQL-backed error test verified the
correlation ID and that submitted password text was absent.

Phase 11 passed Ruff and thirty-two pytest checks. The new tests simulated
database and unexpected API errors and exercised concurrent optimistic writes.
Alembic upgrade, downgrade to base and re-upgrade succeeded on a separate local
PostgreSQL database. The live PyPI advisory scan reported no known
vulnerabilities for locked runtime packages.

Phase 12 passed Ruff and the complete 32-test regression suite. A local
PostgreSQL backup restored to a separate database, and a running Uvicorn process
performed health, readiness, authenticated workspace creation and read using
that restored database. The suite emits a Starlette test-client deprecation
warning. Live PyPI advisory checks, simulated external services, local
PostgreSQL checks, and hosted deployment are separate verification categories.

Phase 02 follow-up passed the locked dependency sync, Ruff, and all 40 pytest
checks on local PostgreSQL. Migration 0006 preserved an existing synthetic user
and passed downgrade/re-upgrade. A real local Uvicorn HTTP flow exercised the
authenticated HTTPS relay fixture for email ownership and password recovery,
including session revocation. SMTP startup and TLS call ordering were checked
with mocks. No hosted database, relay or Render service was tested.

## Receivables and liquidity RAG pilot

Locked dependency sync, Ruff and all **49 pytest checks** passed on Python
3.12 and local PostgreSQL 17. Nine added cases covered exact receivables and
liquidity calculations, threshold findings and idempotency, Persian policy
search, effective dates, revocation, invalid and mixed-currency inputs,
cross-workspace RLS, analyst permissions, allowlisted free routing, and
rejection of forged citations. The provider tests used HTTP mocks and
inspected the minimized outbound request. A below-threshold AI hypothesis
did not create a verified issue.

On a separate disposable PostgreSQL database, migration 0007 upgraded,
downgraded to 0006, and re-upgraded. Restricted role and unscoped RLS checks
passed. A live local Uvicorn smoke test used synthetic data to check liveness,
readiness, authentication, template-based record creation, receivables
analysis and persisted issue retrieval. OpenAPI matched its generated artifact,
and TypeScript declarations were regenerated. The existing Starlette
test-client deprecation warning remains. No hosted database, live AI,
or Render deployment was exercised.

## Document revision and analyst chat refinement

Ruff and all **54 pytest checks** passed against local PostgreSQL 17. New
checks covered full policy reads, repeat-safe replacements and conflicts,
replacement visibility, evidence-backed Persian conversation, period
comparison, owner-only conversation access, policy excerpts, and clarification
for unsupported questions. All suggested English and Persian questions mapped
to supported intents. The existing Starlette TestClient deprecation warning
remains.

Alembic revision 0008 passed upgrade, downgrade to 0007 and re-upgrade in a
disposable database. A running Uvicorn instance on the upgraded schema
passed readiness, authenticated policy replacement, a receivables question
and a follow-up that retrieved the current policy revision. OpenAPI matched
the generated artifact and TypeScript contracts were regenerated.

## Persian RTL frontend integration

The frozen pnpm dependencies installed, TypeScript checked, and the production
Vite build succeeded. The existing backend regression suite passed all 54
tests on local PostgreSQL. Chromium exercised authenticated dashboard data,
record and revision details, CSV upload, record editing, finding status updates,
a grounded Persian analyst answer, cited policy retrieval and a PDF download.
The dashboard and analytics controls rendered without document-level horizontal
overflow at 1200, 768, 390 and 320 pixels. The desktop walkthrough also ran at
1440 pixels. These browser checks used a separate synthetic PostgreSQL
workspace through the live FastAPI API. No live OpenRouter or external data
source was enabled.

## Analyst patterns and readiness

Verified with Python 3.12 and disposable PostgreSQL 16.2, migrations through
0008 and restricted bi_app grants. Locked sync, Ruff, 56 pytest tests,
frontend typecheck and production build passed. Starlette's TestClient
deprecation warning remains. Uvicorn returned ok and ready and served
synthetic dashboard, record, policy, analyst, PDF and Excel requests.
No external AI, real customer data or hosted database was used.

## Analysis profiles and independent verification

On disposable PostgreSQL 16.2, migration 0009 upgraded, rolled back to
0008 and upgraded again. The restricted bi_app runtime passed 78 pytest cases.
Locked dependency sync, Ruff, frontend typecheck and Vite production build
succeeded. The existing Starlette TestClient deprecation warning remains.
A local Uvicorn smoke run completed 96 requests with eight workers across
readiness, finding reads and verified synthetic chat. This is not a production
load benchmark. The sector fixtures reuse a controlled monthly series across
eight example schemas. They do not measure real-world industry accuracy.

The private read-only demo uses a synthetic ledger, precomputed three and six
month outputs and canned questions answered by the local API. The new demo
build passed typechecking and bundling. Its new screens have not been
browser-tested. Hosted PostgreSQL, live AI, backup restoration, external
provider failure drills and production performance remain unverified.
