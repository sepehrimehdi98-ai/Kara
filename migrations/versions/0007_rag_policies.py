from alembic import op

from app.migration_helpers import apply_workspace_policy

revision = "0007_rag_policies"
down_revision = "0006_email_verification"


def upgrade():
    op.execute("""
        CREATE TABLE rag_policies (
            workspace_id uuid NOT NULL,
            dataset_id uuid NOT NULL,
            id uuid NOT NULL DEFAULT gen_random_uuid(),
            domain text NOT NULL CHECK (domain IN ('receivables', 'liquidity')),
            topic text NOT NULL CHECK (topic IN (
                'collections', 'invoice_dispute', 'payment_schedule', 'cash_reserve'
            )),
            title text NOT NULL,
            body text NOT NULL,
            search_text tsvector NOT NULL,
            effective_from date NOT NULL,
            effective_until date,
            created_at timestamptz NOT NULL DEFAULT now(),
            revoked_at timestamptz,
            PRIMARY KEY (workspace_id, id),
            FOREIGN KEY (workspace_id, dataset_id) REFERENCES datasets(workspace_id, id),
            CHECK (effective_until IS NULL OR effective_until >= effective_from)
        );
        CREATE INDEX rag_policies_scope_idx
            ON rag_policies(workspace_id,dataset_id,domain,created_at DESC,id)
            WHERE revoked_at IS NULL;
        CREATE INDEX rag_policies_search_idx ON rag_policies USING GIN(search_text)
            WHERE revoked_at IS NULL;
    """)
    apply_workspace_policy("rag_policies", "workspace_id")


def downgrade():
    op.execute("DROP TABLE rag_policies")
