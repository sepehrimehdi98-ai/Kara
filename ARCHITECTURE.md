# Architecture

FastAPI serves versioned REST endpoints in a modular monolith. Pydantic checks
request boundaries. SQLAlchemy manages PostgreSQL transactions and Alembic
controls schema changes. Domain calculations produce structured evidence before
optional AI enrichment. Keep external I/O behind adapters and outside database
transactions wherever possible.

The planned [domain RAG design](AI_RAG_DESIGN.md) keeps retrieval scope,
structured evidence, and AI recommendations within this modular monolith.
