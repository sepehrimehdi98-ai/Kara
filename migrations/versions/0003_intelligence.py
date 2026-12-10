from alembic import op

from app.migration_helpers import apply_workspace_policy

revision = "0003_intelligence"
down_revision = "0002_data"


def upgrade():
    op.execute("""
        CREATE TABLE issues (
            workspace_id uuid NOT NULL, dataset_id uuid NOT NULL,
            id uuid NOT NULL DEFAULT gen_random_uuid(), fingerprint text NOT NULL,
            finding jsonb NOT NULL,
            status text NOT NULL DEFAULT 'open'
                CHECK (status IN ('open','acknowledged','investigating','resolved')),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (workspace_id, id), UNIQUE (workspace_id, fingerprint),
            FOREIGN KEY (workspace_id,dataset_id) REFERENCES datasets(workspace_id,id)
        );
        CREATE INDEX issues_recent_idx ON issues(workspace_id, created_at DESC, id);
    """)
    apply_workspace_policy("issues", "workspace_id")


def downgrade():
    op.execute("DROP TABLE issues")
