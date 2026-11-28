# Runbook

## Run it
| Goal | Command |
|---|---|
| Local demo, no Supabase, no AI | `.venv\Scripts\python run.py --demo` then open http://127.0.0.1:8000/app (demo sign-in 0300 0000001 / PIN 1234) |
| Same with Gemini on | `.venv\Scripts\python run.py --demo --ai` |
| Against the database in `.env` | `.venv\Scripts\python run.py` |
| Walk a seller from sign-up to delivered | `.venv\Scripts\python scripts\demo.py` (with a server running; refuses non-local servers) |
| Tests | `.venv\Scripts\python -m unittest` (needs `npm ci` in `tools\pglite` once) |

`run.py` starts the web server and the event worker in one process. Production runs the same thing (`Dockerfile`).

## First-time setup
1. `python -m venv .venv` then `.venv\Scripts\python -m pip install -r requirements.txt`
2. `cd tools\pglite` then `npm ci` (test database; needs Node.js 20+)
3. Copy `.env.example` to `.env` and fill the required values (it shows how to generate each secret).
4. `.venv\Scripts\python migrate.py` (on an empty database it applies `db/schema.sql` first).

## Deploy (Render, once the owner has an account)
1. New Blueprint from the GitHub repo; Render reads `render.yaml`.
2. Set the secret values (`DATABASE_URL`, `HASH_SALT`, `PHONE_ENC_KEY`, `ADMIN_ACCESS_TOKEN`, `GEMINI_API_KEY`, `PUBLIC_BASE_URL`).
3. The container runs `migrate.py` and then `run.py`. Health check: `/healthz` returns `{"ok": true, "database": "ok"}`.
4. After deploy: open `/`, sign up a test shop with your own number, place one order on its shop link, ship it, then delete nothing (it is your own data).

## Database (Supabase)
- New migration: add `migrations/NNN_name.sql` (idempotent: `IF NOT EXISTS`), test it on PGlite (the test harness applies every migration), then run `migrate.py` against Supabase.
- Every new table needs `ALTER TABLE … ENABLE ROW LEVEL SECURITY;` (the app connects as the owner; Supabase's public API roles must see nothing). Migration 006 also removes their grants for future tables.
- Back up before a schema change: Supabase dashboard → Database → Backups, or export the public tables (see `docs/PROGRESS.md` for the last backup).

## Secrets
- Never print, paste or commit `.env`. `.env` is in `.gitignore`.
- `PHONE_ENC_KEY` rotation is not built: changing it makes stored phones unreadable. To rotate, decrypt with the old key and re-encrypt with the new one in one script, then swap.
- `HASH_SALT` must never change after launch (customer matching and risk history depend on it).
- `ADMIN_ACCESS_TOKEN` can be changed any time (it only guards `/admin`).

## When something goes wrong
| Symptom | Check |
|---|---|
| Orders stay at "Check ho raha hai" | The worker is not running or is failing: `/admin` shows queued and failed events. Restart the service. |
| AI chat says it could not reach the assistant | Gemini overload or key problem. `/admin` failed events; try `GEMINI_MODEL` / `GEMINI_FALLBACK_MODEL` with another model from Google's model list. Pasted chats and product lists still work without AI (rules). |
| `/healthz` 503 | Database unreachable: check Supabase status and `DATABASE_URL`. |
| A seller is locked out | Five wrong PINs lock for 15 minutes; it clears by itself. PIN reset is not built: verify the seller by phone, then set a new PIN hash with `auth.hash_pin` in a one-off script. |
| Startup says "Missing settings in .env" | The message lists the names (never values) of missing settings. |

## Logs
The app logs event types, short order ids and exception class names only. It never logs phones, names, addresses, PINs or tokens.
