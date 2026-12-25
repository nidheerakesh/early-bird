-- Runs once, when the database folder is empty. Three roles:
--   app_rw     what the app may do. The first migration gives it rights on the tables, and would
--              make it if it were missing. Nobody can sign in as it.
--   app_owner  owns the tables. Only the migrate step has its password.
--   app_login  the API and the worker. It is a member of app_rw, owns nothing, and row security
--              always applies to it.
\getenv owner_password OWNER_DB_PASSWORD
\getenv app_password APP_DB_PASSWORD

CREATE ROLE app_rw NOLOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;

-- The tables apply row security to their owner too. Without BYPASSRLS, a migration that changes
-- rows would quietly change none.
CREATE ROLE app_owner LOGIN NOSUPERUSER BYPASSRLS NOCREATEDB NOCREATEROLE
  PASSWORD :'owner_password';

CREATE ROLE app_login LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE NOREPLICATION
  CONNECTION LIMIT 25 PASSWORD :'app_password';
GRANT app_rw TO app_login;

REVOKE ALL ON DATABASE postgres, template1 FROM PUBLIC;

\set name app
\i /opt/db/database.sql
