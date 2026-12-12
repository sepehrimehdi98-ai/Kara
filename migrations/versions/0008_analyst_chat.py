from alembic import op

from app.migration_helpers import apply_workspace_policy

revision = "0008_analyst_chat"
down_revision = "0007_rag_policies"


def upgrade():
    op.execute("""
        ALTER TABLE rag_policies ADD COLUMN supersedes_id uuid;
        ALTER TABLE rag_policies ADD COLUMN superseded_at timestamptz;
        ALTER TABLE rag_policies ADD FOREIGN KEY (workspace_id, supersedes_id)
            REFERENCES rag_policies(workspace_id, id);
        CREATE UNIQUE INDEX rag_policies_successor_idx
            ON rag_policies(workspace_id, supersedes_id) WHERE supersedes_id IS NOT NULL;
        CREATE TABLE analyst_conversations (
            workspace_id uuid NOT NULL,
            user_id uuid NOT NULL REFERENCES users(id),
            dataset_id uuid NOT NULL,
            id uuid NOT NULL DEFAULT gen_random_uuid(),
            context jsonb NOT NULL,
            last_intent text,
            PRIMARY KEY (workspace_id, id),
            FOREIGN KEY (workspace_id, dataset_id) REFERENCES datasets(workspace_id, id)
        );
        CREATE INDEX analyst_conversations_owner_idx ON analyst_conversations(user_id);
    """)
    apply_workspace_policy("analyst_conversations", "workspace_id")
    op.execute("""
        CREATE POLICY conversation_owner ON analyst_conversations AS RESTRICTIVE
            USING (user_id = nullif(current_setting('app.user_id', true), '')::uuid);
    """)


def downgrade():
    op.execute("""
        DROP TABLE analyst_conversations;
        UPDATE rag_policies SET revoked_at=coalesce(revoked_at, superseded_at) WHERE superseded_at IS NOT NULL;
        ALTER TABLE rag_policies DROP COLUMN superseded_at;
        ALTER TABLE rag_policies DROP COLUMN supersedes_id;
    """)
