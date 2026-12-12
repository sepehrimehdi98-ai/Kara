# Production readiness

The Render Blueprint is staged for review. Automatic deployment is disabled.
It expects an independently configured PostgreSQL database. Neon is the primary
Render test target. See [Phase 02 deployment](PHASE_02_DEPLOYMENT.md) for
portable database and email settings. The scenario
verified here used local PostgreSQL 17 and a local Uvicorn process.

## Release procedure

1. Confirm application and security gates below, then obtain approval to deploy.
2. Use separate Neon migration and runtime roles. Use TLS with full hostname and
   certificate verification for both connections. Start with a direct endpoint
   for migrations. Confirm the runtime role lacks ownership, superuser and
   BYPASSRLS. Scope external credentials to the intended service.
3. Before migration, confirm available Neon point-in-time recovery coverage and
   take an encrypted custom-format backup with a compatible PostgreSQL client.
   Use operator-managed PostgreSQL service and credential files. Test restoring
   the backup into a separate database. Use `pg_dump -Fc -f backup.dump` and
   `pg_restore --exit-on-error --no-owner --no-acl -d restore_target backup.dump`
   against the configured connections, then reapply reviewed runtime grants.
4. Run `uv run alembic upgrade head` from the exact release commit with the
   migration connection. Apply `scripts/grant-runtime.sql` as the schema owner.
   Keep the migration connection outside the application service.
5. Set the Render runtime database URL and approved CORS origins. Configure identity email delivery and leave optional
   AI and acquisition settings unset until each is approved and verified. Confirm the application starts and passes its readiness probe.
6. Monitor error rates, latency, request correlation logs, database saturation,
   and authentication throttling. Verify an authenticated synthetic smoke flow
   with the real production runtime role before accepting business data.

## Rollback

Stop the release on readiness, error rate or integrity regressions. Use the
prior verified application artifact when it is compatible with the upgraded
schema. Prefer a forward migration for schema fixes. For destructive restore,
pause writes, preserve the current database, restore into a separate instance,
validate record counts, checks and grants, then switch the runtime connection
with operator approval. Base downgrade is a disposable-test operation.

## Open release gates

- Validate Neon connectivity, pooling, TLS, migrations, and recovery on the
  actual service. Verify checksums and restore timing for production-sized data.
- Verify email ownership and delivery before permitting real workspace accounts.
- Exercise production ingress limits, egress restrictions and load with realistic
  request and data volumes. Commission an independent security review.
- Complete feature gaps recorded in the phase reports and verify each against
  the intended production workflow.
- Obtain deployment approval and verify the actual Render service and monitoring.

## Migration 0009

Use the existing backup and approval procedure before production rollout.
Upgrade with the schema owner and reapply scripts/grant-runtime.sql before
starting the new API. Version 0009 adds an append-only tenant-scoped profile
history. Downgrading drops that history. Restore a verified backup if needed.
The readiness endpoint checks forced RLS and the runtime role on protected
tables. Production request dependencies also check isolation. Keep external
inference disabled unless explicitly authorized.

Outstanding engineering work includes dataset-specific access rules beyond
workspace roles, comprehensive redaction and key rotation, queue-backed jobs,
broader monitoring, cross-dataset joins, vector retrieval, model calibration
and an independently labeled evaluation corpus. Current pattern estimates
use rolling holdout error only. Do not treat those estimates as causal or
validated forecasts for business decisions.
