-- Run with psql as the provisioning administrator on a new, dedicated database.
\set ON_ERROR_STOP on
BEGIN;
SELECT pg_advisory_xact_lock(hashtext('companion00-init'));
DO $$
BEGIN
  IF current_database() <> 'companion00' THEN
    RAISE EXCEPTION 'Incorrect database for companion00';
  END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'companion00_runtime') THEN
    CREATE ROLE companion00_runtime LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION;
  END IF;
  IF EXISTS (SELECT FROM pg_roles WHERE rolname='companion00_runtime'
             AND (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls))
     OR EXISTS (SELECT FROM pg_auth_members WHERE member = 'companion00_runtime'::regrole)
     OR EXISTS (SELECT FROM pg_database WHERE datname=current_database() AND datdba='companion00_runtime'::regrole)
  THEN RAISE EXCEPTION 'Do not reuse a privileged role'; END IF;
END $$;
REVOKE CONNECT, TEMPORARY ON DATABASE companion00 FROM PUBLIC;
GRANT CONNECT ON DATABASE companion00 TO companion00_runtime;
CREATE SCHEMA IF NOT EXISTS companion00_data;
REVOKE ALL ON SCHEMA companion00_data FROM PUBLIC;
GRANT USAGE ON SCHEMA companion00_data TO companion00_runtime;
ALTER ROLE companion00_runtime IN DATABASE companion00 SET search_path = companion00_data, pg_catalog;
ALTER ROLE companion00_runtime IN DATABASE companion00 SET statement_timeout = '8s';
ALTER ROLE companion00_runtime IN DATABASE companion00 SET lock_timeout = '3s';
ALTER ROLE companion00_runtime IN DATABASE companion00 SET idle_in_transaction_session_timeout = '10s';
SET LOCAL search_path TO companion00_data, pg_catalog;
CREATE TABLE IF NOT EXISTS companion_profiles(
         product TEXT NOT NULL, tenant TEXT NOT NULL, subject TEXT NOT NULL,
         room TEXT PRIMARY KEY, revision INTEGER NOT NULL DEFAULT 0, display TEXT,
         UNIQUE(product,tenant,subject));
CREATE TABLE IF NOT EXISTS companion_messages(
         id BIGSERIAL PRIMARY KEY, room TEXT NOT NULL REFERENCES companion_profiles(room) ON DELETE CASCADE,
         sender TEXT NOT NULL REFERENCES companion_profiles(room),
         client_id TEXT NOT NULL, body TEXT NOT NULL, sent BIGINT NOT NULL,
         UNIQUE(sender,client_id));
CREATE INDEX IF NOT EXISTS companion_room ON companion_messages(room,id);
CREATE TABLE IF NOT EXISTS companion_limits(
         actor TEXT PRIMARY KEY, period BIGINT NOT NULL, hits INTEGER NOT NULL);
GRANT SELECT, INSERT, UPDATE ON companion_profiles, companion_limits TO companion00_runtime;
GRANT SELECT, INSERT ON companion_messages TO companion00_runtime;
GRANT USAGE ON SEQUENCE companion_messages_id_seq TO companion00_runtime;
COMMIT;
