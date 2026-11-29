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

## Deploy (Render)
**Status (2026-11-29): not deployed; the owner chose to run it locally for now.** Render's dashboard asked for a card even for the free plan (Blueprint and plain web service both); Render says the $1 check is not charged. No-card hosts tried or checked did not fit (see `docs/HONESTY.md`). The steps below work once a card is on the Render account.

GitHub's `image` job builds the same image on every push and runs a seller from sign-up to delivered inside it, so a deploy that fails there would have failed on Render too.
1. Sign in at dashboard.render.com (sign up with GitHub is simplest). **New → Blueprint**, connect GitHub, pick `saadbinwaqas949/CODShield`. Render reads `render.yaml`: one free web service `codshield` in Singapore.
2. Render asks for five values. Copy each from your local `.env` (same names): `DATABASE_URL`, `HASH_SALT`, `PHONE_ENC_KEY`, `ADMIN_ACCESS_TOKEN`, `GEMINI_API_KEY`. `HASH_SALT` and `PHONE_ENC_KEY` must be the exact `.env` values, or existing customer data stops matching. Render asks only this once; later changes go in the service's **Environment** tab.
3. **Apply.** The first build takes a few minutes. The container runs `migrate.py`, then `run.py`. Render deploys later commits only after the GitHub tests pass (`autoDeployTrigger: checksPass`).
4. Check: `https://<service>.onrender.com/healthz` returns `{"ok":true,"database":"ok"}`. Links use that address until you set `PUBLIC_BASE_URL` (own domain).
5. Proxy check (once): the rate limits must see the real caller, not an address a caller makes up. Run from PowerShell with your admin token:
   `curl.exe -s -H "X-Admin-Token: <token>" -H "X-Forwarded-For: 203.0.113.7" "https://<service>.onrender.com/api/admin/request-check?probe=203.0.113.7"`
   Good: `"rate_limit_uses_probe":false`. Then run it without the `X-Forwarded-For` header: `forwarded_for_entries` is the number of proxies; set `TRUSTED_PROXY_HOPS` to it if it is not 1.
6. After deploy: open `/`, sign up a test shop with your own number, place one order on its shop link, ship it. It is your own data; nothing needs deleting.
- Free plan: the service sleeps after 15 minutes without visitors and takes about a minute to wake (a customer opening a link waits that long). A paid instance stays awake.

## Integrations
- **Modes.** Everything starts in fake mode. Live needs your switch: `COURIERS_LIVE=tcs,leopards`, `PAYMENTS_LIVE=jazzcash`, `SMS_MODE=live`, `SHEETS_MODE=live` (plus their keys, `.env.example`). Never switch one on before a real test (`docs/OWNER_TODO.md`).
- **Seller keys** for couriers and prepaid are encrypted with `SECRETS_ENC_KEY` (or `PHONE_ENC_KEY`). Back it up like `PHONE_ENC_KEY`; changing it makes saved keys unreadable (sellers re-enter them).
- **Courier tracking** runs in the worker about once a minute (`WORKER_TICK_SECONDS`): each parcel is checked 60 minutes after shipping, then every 180 minutes (`COURIER_FIRST_POLL_MINUTES`, `COURIER_POLL_MINUTES`). Failures back off up to 12 hours and stop after 12 tries; `/admin` shows how many are failing or stopped. The seller can always tap Delivered/Returned.
- **Courier webhooks:** each seller's courier screen shows a private address `/api/hooks/courier/<courier>/<token>`. A call only makes us re-check tracking.
- **Bill payments:** manual screenshots wait in `/admin` → Bill payments → Approve/Reject (the reason is shown to the seller). Hosted payments are confirmed with the provider before they count; fake and sandbox ones never count as money.
- **SMS:** queued after shipping, sent 9:00-21:00 Pakistan time, three tries. Customers stop it from the tracking page (`/t/<token>`).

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
