from alembic import op

revision = "0001_identity"
down_revision = None


def upgrade():
    op.execute("""
        CREATE TABLE users (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            email text UNIQUE NOT NULL, password_hash text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE TABLE sessions (
            digest text PRIMARY KEY, user_id uuid NOT NULL REFERENCES users(id),
            expires_at timestamptz NOT NULL
        );
        CREATE INDEX sessions_user_idx ON sessions(user_id);
        CREATE TABLE recovery_tokens (
            digest text PRIMARY KEY, user_id uuid NOT NULL REFERENCES users(id),
            expires_at timestamptz NOT NULL
        );
        CREATE INDEX recovery_tokens_user_idx ON recovery_tokens(user_id);
        CREATE TABLE auth_attempts (
            bucket text NOT NULL, window_id bigint NOT NULL, count integer NOT NULL,
            PRIMARY KEY (bucket, window_id)
        );
        CREATE INDEX auth_attempts_window_idx ON auth_attempts(window_id);
        CREATE TABLE workspaces (
            id uuid PRIMARY KEY, name text NOT NULL,
            currency text NOT NULL, timezone text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE TABLE memberships (
            workspace_id uuid NOT NULL REFERENCES workspaces(id),
            user_id uuid NOT NULL REFERENCES users(id),
            role text NOT NULL CHECK (role IN ('owner','administrator','analyst','viewer')),
            PRIMARY KEY (workspace_id, user_id)
        );
        CREATE INDEX memberships_user_idx ON memberships(user_id);
        CREATE TABLE invitations (
            workspace_id uuid NOT NULL REFERENCES workspaces(id),
            digest text PRIMARY KEY, email text NOT NULL,
            role text NOT NULL CHECK (role IN ('administrator','analyst','viewer')),
            expires_at timestamptz NOT NULL,
            accepted_at timestamptz
        );
        CREATE INDEX invitations_workspace_idx ON invitations(workspace_id);
        CREATE TABLE audit_events (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            workspace_id uuid NOT NULL REFERENCES workspaces(id),
            actor_id uuid NOT NULL REFERENCES users(id), action text NOT NULL,
            occurred_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX audit_events_workspace_idx ON audit_events(workspace_id, id DESC);
    """)
    apply_workspace_policy("workspaces", "id")
    for table in ("memberships", "invitations", "audit_events"):
        apply_workspace_policy(table, "workspace_id")
    op.execute("""
        CREATE POLICY memberships_discovery ON memberships FOR SELECT USING (
            nullif(current_setting('app.workspace_id', true), '') IS NULL
            AND user_id = nullif(current_setting('app.user_id', true), '')::uuid
        )
    """)


def apply_workspace_policy(table, column):
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"""
        CREATE POLICY workspace_boundary ON {table}
        USING ({column} = nullif(current_setting('app.workspace_id', true), '')::uuid)
    """)


def downgrade():
    op.execute("""
        DROP TABLE audit_events, invitations, memberships, workspaces,
                   auth_attempts, recovery_tokens, sessions, users
    """)
