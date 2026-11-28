# Progress log

Newest first. Each entry: what changed, how it was checked.

## 2026-11-29: Supabase cleanup
- Live project renamed from the default email-based name to `codshield` (org "CODSheild", region ap-southeast-1, PostgreSQL 17.11).
- Backup of every public table before any change: `C:\Users\Saad\Desktop\CODShield_backups\supabase_public_tables_2026-11-29.json` (outside the repo; holds demo data only).
- `migrations/006_rls_hardening.sql`: row security on `call_sessions` and `schema_migrations` (both were readable with the public anon key); revoked all table grants from Supabase's `anon` and `authenticated` roles, now and for future tables. Grants went from 36 to 0. The app connects as the owner and is unaffected.
- `migrations/007_drop_unused_vector.sql`: dropped `products.embedding` (never written; 0 of 3 rows had a value) and the `vector` extension.
- Supabase Security Advisor after the change: 0 errors, 0 warnings (was 0 errors, 1 warning plus the two unprotected tables). The 18 "info" items are "row security on, no policy", which is intended: only the app's owner connection reads these tables.
- Tests after the change: 60 passed.

## 2026-11-29: Repo cleanup
- Flattened `COD_Sheild\NVIDIA_Project\codshield` to `COD_Sheild`; removed old agent files and the study guide. Details in `docs/CLEANUP_LOG.md`.
- Baseline test run in a fresh `.venv`: `.venv\Scripts\python -m unittest` → `Ran 60 tests ... OK` (Python 3.14.8, Windows 11). Same count as the last recorded run (60, 2026-11-25).
