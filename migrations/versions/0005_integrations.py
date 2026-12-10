from alembic import op

from app.migration_helpers import apply_workspace_policy

revision = "0005_integrations"
down_revision = "0004_reports"


def upgrade():
    op.execute("""
        CREATE TABLE integration_keys (
            workspace_id uuid NOT NULL, dataset_id uuid NOT NULL,
            id uuid NOT NULL DEFAULT gen_random_uuid(), digest text NOT NULL,
            label text NOT NULL, created_by uuid NOT NULL REFERENCES users(id),
            expires_at timestamptz NOT NULL, revoked_at timestamptz,
            PRIMARY KEY (workspace_id, id), UNIQUE (workspace_id,digest),
            FOREIGN KEY (workspace_id,dataset_id) REFERENCES datasets(workspace_id,id)
        );
        CREATE TABLE integration_events (
            workspace_id uuid NOT NULL, key_id uuid NOT NULL,
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            action text NOT NULL, occurred_at timestamptz NOT NULL DEFAULT now(),
            FOREIGN KEY (workspace_id,key_id) REFERENCES integration_keys(workspace_id,id)
        );
        CREATE INDEX integration_events_key_idx ON integration_events(workspace_id, key_id, id DESC);
    """)
    for table in ("integration_keys", "integration_events"):
        apply_workspace_policy(table, "workspace_id")


def downgrade():
    op.execute("DROP TABLE integration_events, integration_keys")
