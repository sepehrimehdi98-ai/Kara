# Security report

Locally verified API controls include explicit CORS origins, bounded request
bodies, correlation IDs, redacted errors, Argon2id credential hashing,
opaque expiring sessions, durable rate buckets, role checks and PostgreSQL RLS.
PostgreSQL tests use a non-owner role with no BYPASSRLS. Composite foreign keys
protect tenant ownership and append-only application grants protect audit records
and report snapshots. Concurrency checks verified optimistic record updates.

OpenRouter verification used synthetic data and mocked HTTP. The dependency
audit returned no known vulnerabilities for locked runtime dependencies.
Website discovery is disabled by default and was tested with simulated sources.

Open release gates include an independent production security review, verified
email ownership and recovery delivery, proxy-aware distributed rate-limit
testing, production connector egress testing, and load testing with real workload
shapes. Runtime RLS depends on authenticated scope assignment by the application.

The Phase 02 follow-up added email ownership verification and revocation of
pre-verification sessions. Codes are expiring, single-use and stored as digests.
SMTP requires certificate verification. Local HTTPS transport and the complete
synthetic verification and recovery flow passed. Real inbox delivery and
hosting-provider network controls still need target verification.

The RAG pilot forces RLS on policy documents, applies domain and dataset filters
and uses a composite foreign key. Owners and administrators manage documents.
Only an owner can request the server-disabled-by-default external path.
No document text, record identifiers, search text or monetary amounts enter
the OpenRouter request. The model returns controlled action and hypothesis
codes, and unknown or unrelated citations are rejected. Workspace-wide
membership still governs dataset reading within the workspace. Branch and
department ACLs are outside the verified pilot.
