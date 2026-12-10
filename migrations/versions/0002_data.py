from alembic import op

from app.migration_helpers import apply_workspace_policy

revision = "0002_data"
down_revision = "0001_identity"


def upgrade():
    op.execute("""
        CREATE TABLE datasets (
            workspace_id uuid NOT NULL REFERENCES workspaces(id),
            id uuid NOT NULL DEFAULT gen_random_uuid(),
            name text NOT NULL, fields jsonb NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (workspace_id, id), UNIQUE (workspace_id, name)
        );
        CREATE TABLE records (
            workspace_id uuid NOT NULL, dataset_id uuid NOT NULL,
            id uuid NOT NULL DEFAULT gen_random_uuid(),
            data jsonb NOT NULL, fingerprint text NOT NULL,
            source jsonb NOT NULL, version integer NOT NULL DEFAULT 1,
            created_at timestamptz NOT NULL DEFAULT now(),
            deleted_at timestamptz,
            PRIMARY KEY (workspace_id, dataset_id, id),
            FOREIGN KEY (workspace_id, dataset_id) REFERENCES datasets(workspace_id,id)
        );
        CREATE UNIQUE INDEX records_unique_active ON records(workspace_id,dataset_id,fingerprint)
            WHERE deleted_at IS NULL;
        CREATE TABLE record_revisions (
            workspace_id uuid NOT NULL, dataset_id uuid NOT NULL, record_id uuid NOT NULL,
            version integer NOT NULL, data jsonb NOT NULL,
            actor_id uuid NOT NULL REFERENCES users(id),
            operation text NOT NULL, occurred_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (workspace_id,dataset_id,record_id,version),
            FOREIGN KEY (workspace_id,dataset_id,record_id)
                REFERENCES records(workspace_id,dataset_id,id)
        );
    """)
    for table in ("datasets", "records", "record_revisions"):
        apply_workspace_policy(table, "workspace_id")


def downgrade():
    op.execute("DROP TABLE record_revisions, records, datasets")
