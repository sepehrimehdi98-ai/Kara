# AI engine

The optional OpenRouter sample route sends only hardcoded synthetic context
and a fixed topic. Each request fetches current model pricing, accepts specific
free-tagged models with explicitly zero prices, and rejects router aliases.
Inference disables provider fallback and tries at most three verified models.
Validated output must cite supplied evidence IDs. Outages return an unavailable
result. No live credentials or model calls were used in verification.

Business context, conversation persistence, caching, streaming, and account
billing controls remain future work.

See [the domain RAG and corrective-action design](AI_RAG_DESIGN.md) for the
planned retrieval policies, evidence contracts, and release checks.

## Implemented pilot

Receivables and liquidity combine deterministic calculations with PostgreSQL
full-text retrieval of dataset-scoped policy excerpts. Persian search normalizes
Arabic forms of kaf and yeh. Owners can opt into external AI for a single
request when the server enables `OPENROUTER_RAG_ENABLED` and sets an API key.
The request sends controlled signal and policy-topic labels plus ephemeral
citation labels. Amounts, invoice IDs, full documents and search text stay local.
Model choices are allowlisted and citation relationships are validated locally.
An unverified hypothesis remains separate from verified issues. On failure,
existing deterministic actions remain available. No live OpenRouter call was
made during testing. The remaining domains and semantic retrieval are planned.
