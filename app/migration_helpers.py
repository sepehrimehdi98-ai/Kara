from alembic import op


def apply_workspace_policy(table, column):
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"""
        CREATE POLICY workspace_boundary ON {table}
        USING ({column} = nullif(current_setting('app.workspace_id', true), '')::uuid)
    """)
