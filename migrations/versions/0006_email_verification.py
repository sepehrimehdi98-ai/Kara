from alembic import op

revision = "0006_email_verification"
down_revision = "0005_integrations"


def upgrade():
    op.execute("""
        ALTER TABLE users ADD COLUMN email_verified_at timestamptz;
        CREATE TABLE email_verification_tokens (
            digest text PRIMARY KEY,
            user_id uuid NOT NULL UNIQUE REFERENCES users(id),
            expires_at timestamptz NOT NULL
        );
    """)


def downgrade():
    op.execute("""
        DROP TABLE email_verification_tokens;
        ALTER TABLE users DROP COLUMN email_verified_at;
    """)
