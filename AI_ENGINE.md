# AI engine

The optional OpenRouter sample route sends only hardcoded synthetic context
and a fixed topic. Each request fetches current model pricing, accepts specific
free-tagged models with explicitly zero prices, and rejects router aliases.
Inference disables provider fallback and tries at most three verified models.
Validated output must cite supplied evidence IDs. Outages return an unavailable
result. No live credentials or model calls were used in verification.

Business context, conversation persistence, caching, streaming, and account
billing controls remain future work.
