from alembic import op

from app.migration_helpers import apply_workspace_policy

revision = "0009_profiles"
down_revision = "0008_analyst_chat"


def upgrade():
    op.execute("""
        CREATE TABLE analysis_profiles (
            workspace_id uuid NOT NULL, dataset_id uuid NOT NULL,
            version integer NOT NULL CHECK (version > 0),
            approved_by uuid NOT NULL REFERENCES users(id),
            created_at timestamptz NOT NULL DEFAULT now(),
            mapping jsonb,
            PRIMARY KEY (workspace_id, dataset_id, version),
            FOREIGN KEY (workspace_id, dataset_id) REFERENCES datasets(workspace_id, id)
        )
    """)
    apply_workspace_policy("analysis_profiles", "workspace_id")


def downgrade():
    op.drop_table("analysis_profiles")
