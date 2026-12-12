# Database schema

Migration 0001 creates users, hashed session and recovery tokens, authentication
rate buckets, workspaces, memberships, invitations, and append-only application
audit events. Foreign keys constrain identity references. Memberships, audit
events and invitations have workspace indexes.

Workspace-owned tables use forced PostgreSQL RLS with a transaction-local
workspace ID. Membership discovery also permits the authenticated actor's own
memberships before workspace scope is assigned. API authorization checks role
and membership before accessing scoped business records. The runtime role must
be separate from the migration owner and have neither superuser nor BYPASSRLS.
The workspace setting is application-controlled and does not protect against a
compromised SQL execution path.

Migration 0002 adds typed dataset definitions, JSONB records with source
metadata, and append-only record revisions. Composite foreign keys tie every
record and revision to its workspace. A partial unique index rejects duplicate
active rows using a canonical payload fingerprint.

Migration 0003 adds workspace-scoped findings with unique evidence fingerprints,
status, timestamps, and a composite dataset foreign key.

Migration 0004 adds immutable report snapshots with per-dataset, period and
currency versioning.

Migration 0005 adds tenant-scoped hashed integration credentials and keyed read
audit events. Foreign keys constrain dataset scope.

Migration 0006 adds `users.email_verified_at` and a table holding the digest and
expiration of at most one current email verification code per user. Existing
users retain their identities and start with no verified email timestamp.

Migration 0007 adds `rag_policies`, scoped by workspace, dataset and domain
with a composite dataset foreign key, forced RLS, a partial active-policy
index and a PostgreSQL full-text index. The runtime can insert and read policy
records and update only the revocation timestamp. Verified domain findings
reuse the existing issue and audit storage.

Migration 0008 adds policy revision links, a unique successor per revision
and a supersession timestamp. Superseded policies are excluded from new
retrieval. Downgrade retires previously superseded documents before dropping
their revision links, to prevent both revisions from becoming active.
Conversation context is stored in `analyst_conversations` under forced workspace
RLS and a restrictive actor policy. Questions and generated answer text are
excluded from the table.
