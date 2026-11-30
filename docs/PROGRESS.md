# Progress log

Newest first. Each entry: what changed, how it was checked.

## 2026-11-29: Round 2b integrations (fake mode first)
- **Couriers:** TCS from its official manual; Leopards, PostEx, Trax and M&P from community code (their own documents are behind merchant logins). Booking, labels, tracking and cancel where the source covers them; tracking polls with back-off; final statuses become normal outcome events; webhooks only trigger a re-check. Sellers can also book by hand and still get tracking when their account is saved.
- **Bill payments:** manual screenshot flow with owner review, JazzCash and Safepay hosted checkout. Off until `BILL_PAYMENTS=on`.
- **Prepaid link** for high-risk orders on the confirmation page, to the seller's own account; conversion and prepaid-vs-COD return rates on the results page and in `/admin`. Test payments never ship parcels with nothing to collect.
- **SMS tracking link** through SendPK (chosen after checking prices and rules), with a customer tracking page and opt-out.
- **Google Sheets and CSV** two-way sync for products and orders.
- Checked: 133 offline tests (31 new) run every adapter against recorded replies. In the browser: TCS account, booking, label and tracking until the background poller marked the parcel delivered; the prepaid box on a high-risk confirmation page; the sync page; the payment result and tracking pages. Nothing was tested with real credentials (`docs/HONESTY.md`).
- CI then caught a missing package: form posts (JazzCash returns, form-encoded courier pushes) need `python-multipart`, which was in the laptop's venv but not in `requirements.txt`. Added and pinned (0.0.34); CI green.

## 2026-11-29: Simple English as a third language; staying local
- **English:** every page (seller app, shop, confirmation link, AI chat, landing) now has Roman Urdu, Urdu and simple English. A language picker replaces the old two-way button. A seller's language (`migrations/009_english.sql`) sets the default for their app, their shop and confirmation pages, and the WhatsApp confirmation message; customers can switch on any page. The AI chat page, which had fixed two-language labels, now uses the same strings. Risk reasons are shown in plain English too.
- **Stale scripts:** the browser kept an old cached `i18n.js` and the landing page went blank. Static files are now always re-checked with the server (`Cache-Control: no-cache`, a cheap 304 when unchanged), and a missing language table no longer crashes a page.
- **Hosting:** not deployed, the owner's choice for now. Render asked for a card even for the free plan. Back4app's free plan ran the app (69 MB, reached Supabase) but its address expires after 60 minutes and each query took about 460 ms from the US; details in `docs/HONESTY.md`.
- Checked: 102 offline tests (new: `tests/test_i18n.py` runs every page's strings in Node; an English shop end to end in `tests/test_seller_flow.py`; static caching). In the browser at 375×812: landing, sign-up, orders, risk reasons, Settings, shop, confirmation page (English and Urdu right to left) and AI chat.

## 2026-11-29: Ready for Render
- **Rate limits behind a proxy:** the limiter used the left-most `X-Forwarded-For` entry, which any caller can make up, so the shop-order and sign-up limits could be skipped by sending a new fake address each time. It now trusts only the entries proxies appended (`TRUSTED_PROXY_HOPS`, default 1). Render's docs do not say how their proxy writes the header, so `/api/admin/request-check` checks it once after deploy (positions only, no addresses).
- **Links on Render** default to the service's own address (`RENDER_EXTERNAL_URL`); the session cookie is always `Secure` on an https site.
- **`render.yaml`:** it still forced `gemini-3.6-flash` (the overloaded model) and that model's cost rates; now the code's Flash-Lite default runs, with Flash-Lite's paid price ($0.30 in / $2.50 out per million tokens, Google's pricing page on 2026-11-29). Deploys wait for the GitHub tests (`autoDeployTrigger: checksPass`). `PUBLIC_BASE_URL` is no longer asked for.
- **Dockerfile:** its own health check called port 8000 while Render runs the app on 10000; it now follows `PORT`.
- **CI `image` job:** builds the production image, runs it on `PORT=10000` against an empty PostgreSQL 17, checks the pages and `/healthz`, and walks a seller from sign-up to delivered inside the container.
- Checked: 98 offline tests pass locally (7 new in `tests/test_deploy.py`). The Supabase address in `.env` is the session pooler (IPv4), which Render can reach.

## 2026-11-29: Supabase migrated to the seller app
- Backup before the change: `C:\Users\Saad\Desktop\CODShield_backups\supabase_public_tables_2026-11-29_before_008.json` (outside the repo; demo data only: 1 seller, 7 orders).
- Checked first: no duplicate `(order, attempt)` rows in `confirmation_calls` (the new unique index would have failed); no queued or failed events.
- `migrate.py` applied `008_seller_app.sql`. After: 21 tables, all with row security; 0 table grants to `anon`/`authenticated`.
- `.env` got the now-required `HASH_SALT` and a new `ADMIN_ACCESS_TOKEN` (generated locally, never printed). Old demo customers were hashed with the removed public fallback salt, so they will not match new orders; demo data only.
- Live end-to-end run against Supabase (in-process, scripted seller and customer): sign-up → products → shop-link order → medium risk → confirmation link → address change → confirmed → Ship → Delivered, 0 handler failures. The test shop and all its rows were deleted afterwards; 1 seller (the old Demo Store) remains.
- Latency from this laptop: ~110 ms per query to Singapore, so the scripted run took ~38 s. Production must run in the same region (`render.yaml`: Singapore). Added a small connection pool (saves ~0.7 s connect per request).

## 2026-11-29: Gemini live checks (made-up data)
- `gemini-3.6/3.7/3.8-flash` returned 503 "high demand" or timed out; `gemini-3.5-flash-lite` answered in ~1 s. Default switched to Flash-Lite (also the cheaper model the memo asked for), with one fallback model on overload.
- Live with the real key: pasted Roman Urdu chat → correct order draft (1.0 s); rate-list photo → 4/4 products with exact prices incl. an Urdu line (1.8 s); AI sales chat on a shop link → read-back and order placed (~2 s per reply). Voice notes not tested live.

## 2026-11-29: Product built (step 6)
Commits `474fbc4` … see `git log`. Checked by 91 offline tests (most on a real PostgreSQL via PGlite) and a browser walk-through at 375×812.
- **Seller accounts:** phone + PIN (scrypt, 5 tries then 15-minute lock), session cookie, everything scoped per seller. `HASH_SALT` required (Part B blocker 4 fixed).
- **Orders without Meta approval:** shop order link with read-back, AI chat link per shop, pasted chat → draft, manual entry. Prices and stock from locked rows; changed price → new read-back.
- **Confirmation link** forwarded from the seller's own WhatsApp (`wa.me`), customer confirms / cancels / corrects address / opts out of calls. Link tokens stored as hashes.
- **Ship** is a seller tap (no more automatic fake dispatch), manual courier by default, one billing row per shipped order. Status map: `cleared`/`confirmed` → `cancelled` added (`docs/STATUS_MAP.md`).
- **Products:** typed list, sheet/CSV, price-list photo, voice note (Gemini), review before saving; photos stored in the database.
- **Results page** with measured numbers only; **usage page** with the plan and this month's bill; **admin view** with no customer data.
- **Risk:** phone return history is per seller (cross-seller sharing waits for legal review); 55 more cities recognized.
- **Removed:** the single-shop `/staff` page (its product API listed every seller's products).
- **Ops:** `run.py` (web + worker; `--demo`), `scripts/demo.py`, Dockerfile, `render.yaml`, CI workflow, `migrate.py` builds an empty database.
- **Docs:** README, `HONESTY.md`, `RUNBOOK.md`, `STATUS_MAP.md`, `OWNER_TODO.md`, `FILE_MAP.md`.
- **Not done (needs the owner or real credentials):** deployment, courier API booking (PostEx fields not public), payment collection, live Twilio and voice-note tests. See `docs/OWNER_TODO.md`.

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
