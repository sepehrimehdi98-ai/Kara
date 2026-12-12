-- Run as schema owner using psql -v app_role=your_precreated_nonowner_role
GRANT CONNECT ON DATABASE :"DBNAME" TO :"app_role";
GRANT USAGE ON SCHEMA public TO :"app_role";
GRANT SELECT, INSERT, UPDATE ON users TO :"app_role";
GRANT SELECT, INSERT, DELETE ON sessions, recovery_tokens, email_verification_tokens, auth_attempts TO :"app_role";
GRANT UPDATE ON auth_attempts TO :"app_role";
GRANT SELECT, INSERT ON workspaces, memberships, audit_events TO :"app_role";
GRANT DELETE ON memberships TO :"app_role";
GRANT SELECT, INSERT, UPDATE ON invitations TO :"app_role";
GRANT USAGE ON SEQUENCE audit_events_id_seq TO :"app_role";
GRANT SELECT, INSERT ON datasets, records, record_revisions TO :"app_role";
GRANT UPDATE ON records TO :"app_role";
GRANT SELECT, INSERT, UPDATE ON issues TO :"app_role";
GRANT SELECT, INSERT ON reports TO :"app_role";
GRANT SELECT, INSERT, UPDATE ON integration_keys TO :"app_role";
GRANT SELECT, INSERT ON integration_events TO :"app_role";
GRANT USAGE ON SEQUENCE integration_events_id_seq TO :"app_role";
GRANT SELECT, INSERT ON rag_policies TO :"app_role";
GRANT UPDATE (revoked_at) ON rag_policies TO :"app_role";
