"""Check the already migrated runtime connection without writing records."""

import argparse
import sys

from sqlalchemy.exc import SQLAlchemyError

from app.config import Settings
from app.database import make_engine, postgres_url, query


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-tls", action="store_true", help="Require a verified TLS connection")
    options = parser.parse_args()
    settings = Settings()
    if settings.database_url is None:
        sys.exit("DATABASE_URL is required")
    if options.require_tls and postgres_url(settings.database_url).query.get("sslmode") != "verify-full":
        sys.exit("DATABASE_URL must specify sslmode=verify-full")
    engine = make_engine(settings.database_url)
    try:
        with engine.connect() as conn:
            capable = query(conn, """
                SELECT r.rolsuper OR r.rolbypassrls OR pg_has_role(t.relowner, 'MEMBER')
                FROM pg_roles r CROSS JOIN pg_class t
                WHERE r.rolname=current_user AND t.oid='workspaces'::regclass
            """).scalar_one()
            if capable:
                sys.exit("Use a non-owner runtime role without superuser or BYPASSRLS")
            if options.require_tls and not query(conn, """
                SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()
            """).scalar_one():
                sys.exit("The database connection must use TLS")
            query(conn, "SELECT email_verified_at FROM users LIMIT 0")
            query(conn, "SELECT digest FROM email_verification_tokens LIMIT 0")
            if query(conn, "SELECT EXISTS(SELECT 1 FROM rag_policies)").scalar_one():
                sys.exit("RAG policies are visible without tenant scope")
            if query(conn, "SELECT EXISTS(SELECT 1 FROM workspaces)").scalar_one():
                sys.exit("Workspace rows are visible without tenant scope")
    except SQLAlchemyError:
        sys.exit("Runtime connection or schema/grants check failed")
    finally:
        engine.dispose()
    print("Runtime role, schema access and unscoped workspace isolation verified")


if __name__ == "__main__":
    main()
