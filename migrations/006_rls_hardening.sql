-- The app connects as the table owner and never uses Supabase's public API.
-- Row security with no policies hides tables from the API roles; two tables
-- were missing it, so their rows were readable with the public anon key.
-- (schema_migrations is created by migrate.py, so it may not exist when run by hand.)
ALTER TABLE IF EXISTS call_sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE IF EXISTS schema_migrations ENABLE ROW LEVEL SECURITY;

-- On Supabase, also drop the API roles' table grants, now and for future tables.
-- Plain PostgreSQL (tests, local runs) has no such roles, so this is skipped there.
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon')
     AND EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
    EXECUTE 'REVOKE ALL ON ALL TABLES IN SCHEMA public FROM anon, authenticated';
    EXECUTE 'REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM anon, authenticated';
    EXECUTE 'ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM anon, authenticated';
    EXECUTE 'ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON SEQUENCES FROM anon, authenticated';
  END IF;
END $$;
