# File map

One line per file: path, then purpose. Updated 2026-11-29 after the seller-app build. Generated files (`.venv/`, `__pycache__/`, `tools/pglite/node_modules/`, `uploads/`) are not listed.

## Root
| Path | Purpose |
|---|---|
| `README.md` | What the product is, two-minute demo, how to run, pages, tests, limitations |
| `CLAUDE.md` | Short pointer for AI assistants: read the brief, follow the rules |
| `codshield-finale.md` | Owner brief: instructions (Part A) and verified context (Part B) |
| `LICENSE` | MIT licence |
| `requirements.txt` | Exact Python package versions |
| `.env.example` | Every setting, with how to generate each secret (no values) |
| `.gitignore`, `.dockerignore` | Keep `.env`, venvs, caches and Node packages out of git and images |
| `Dockerfile` | Production image: runs `migrate.py`, then `run.py` |
| `render.yaml` | Render deployment blueprint (secrets set in the dashboard) |
| `.github/workflows/tests.yml` | CI: offline test suite (PGlite), then builds the production image and walks a seller through it on PostgreSQL 17 |
| `.claude/launch.json` | Local preview config (`run.py --demo` on port 8765) |

## Application
| Path | Purpose |
|---|---|
| `run.py` | One command: web server + event worker; `--demo` starts a throwaway local database with a demo shop |
| `config.py` | Settings from the environment, startup check (names of missing settings only), `hash_salt()` with no fallback |
| `web_gateway.py` | FastAPI app: pages, `/healthz`, customer AI chat API, call webhooks; mounts the routers below |
| `seller_api.py` | `/api/seller/*`: sign-up/login, settings, products and imports, orders (create, parse chat, send link, decide, ship, outcome), usage, results, inbox |
| `public_api.py` | Shop order link API, confirmation link API, product photos (`/img/<id>`) |
| `admin_api.py` | `/api/admin/overview`: every shop's usage, bill, link rates, AI cost; no customer data. `/api/admin/request-check`: how proxy headers arrive (positions only) |
| `auth.py` | PIN hashing (scrypt), lockout, session cookie, `current_seller` dependency |
| `deps.py` | Per-request database connection and an in-memory rate limiter |
| `orders_service.py` | Direct orders (shop link, paste, manual) from locked product rows; confirmation-link tokens; WhatsApp message and `wa.me` link |
| `importers.py` | Product lists (typed, sheet/CSV, photo, voice) and pasted chats → drafts for the seller to review; rules offline, Gemini when on |
| `billing.py` | Price plan and the per-shipped-order meter |
| `events.py` | Pydantic event models and the allowed order status moves (`TRANSITIONS`) |
| `handlers.py` | Event handlers: AI sales agent, order creation, `set_status()`, address cleaning, risk, confirmation start, ship, seller decisions, delivery learning, staff handoff |
| `worker.py` | Polls the events table, runs handlers, retries; `handle_now` runs a seller tap's handlers in the request |
| `db.py` | PostgreSQL connection (`DB_SINGLE_CONNECTION` mode for the local demo), `save_event`, `mark_done` |
| `gateway.py` | Starts a chat conversation (customer upsert, phone hash and encryption) and saves inbound messages |
| `phone_crypto.py` | Pakistani phone normalisation and Fernet encryption |
| `llm.py` | Gemini: chat via the OpenAI-compatible endpoint; JSON/image/audio via the native API with one fallback model; logs token use |
| `risk.py` | Rule-based return-risk score with reasons; customer-history credibility blend |
| `address_clean.py` | Rule-based Pakistani address parser and quality flags; 59 cities |
| `call_agent.py` | Confirmation dialogue and `finish_call` (also records link answers) |
| `call_providers/browser.py`, `call_providers/twilio.py` | Older browser-call demo and Twilio calls (mock-tested only) |
| `couriers/__init__.py` | Courier interface and adapter choice |
| `couriers/manual.py` | Default: seller books their own courier; stores the name and tracking number they type |
| `couriers/sandbox.py` | Fake tracking numbers for tests and demos |
| `couriers/tcs.py` | TCS from its official manual: book, label, track, cancel |
| `couriers/leopards.py`, `couriers/postex.py`, `couriers/trax.py`, `couriers/mnp.py` | Other couriers from community code; each SPEC lists what is unverified |
| `courier_sync.py` | Tracking polls with back-off, final status -> outcome event, webhook nudges |
| `httpclient.py`, `replay.py`, `fixtures/` | Outbound HTTP with retries; fake mode answers from recorded replies (each fixture names its source) |
| `secretbox.py` | Encrypts sellers' courier/payment keys |
| `payments/` | JazzCash and Safepay hosted checkout adapters (fake / sandbox / live) |
| `billpay.py` | Sellers paying their bill: manual screenshot, hosted checkout, owner review |
| `prepaid.py` | Prepaid option for high-risk orders, seller checks, conversion and return-rate numbers |
| `sms.py` | SendPK tracking SMS: queue, hours, opt-out, retries |
| `sync_rows.py`, `sheets.py` | CSV and Google Sheets two-way sync for products and orders |
| `integrations_api.py` | Seller API for connections, labels, tracking, prepaid checks, bills, CSV and sheet sync |
| `pay_api.py` | Public payment returns, fake checkout pages, Safepay and courier webhooks, tracking page API, prepaid on the confirmation link |
| `data/areas.csv` | Areas and spellings for Lahore, Karachi, Islamabad, Rawalpindi |

## Web (`web/`)
| Path | Purpose |
|---|---|
| `landing.html` | Landing page with honest pricing and sign-up |
| `app.html`, `static/app.js` | Seller app (single page, hash routes) |
| `shop.html`, `static/shop.js` | Customer order page for one shop |
| `confirm.html` | Customer confirmation link page (with the prepaid option on high-risk orders) |
| `track.html` | Customer tracking page (`/t/<token>`), SMS opt-out |
| `paid.html` | Result page after a hosted payment |
| `chat.html` | Customer AI chat on a shop's chat link (three languages) |
| `admin.html` | Admin view |
| `call.html` | Older browser confirmation-call page |
| `static/base.css` | Shared styles (mobile first, right-to-left aware) |
| `static/i18n_more.js` | Seller app strings for connections, bills and sync (three languages) |
| `static/i18n.js` | Roman Urdu, Urdu and simple English strings, risk reasons in all three, and the language picker |
| `static/util.js` | Fetch wrapper, escaping, money, toasts, image shrinking |

## Database
| Path | Purpose |
|---|---|
| `db/schema.sql` | Base tables (applied automatically by `migrate.py` on an empty database) |
| `migrations/002`–`007` | Call sessions, address flags, event retries, product details and handoff, row security, drop unused vector column |
| `migrations/008_seller_app.sql` | Seller sign-in and settings, sessions, product `active`, customer call opt-out, confirmation links, courier fields, billing meter, product photos, AI cost per seller |
| `migrations/009_english.sql` | Sellers may choose English (`language` = `en`) |
| `migrations/010_integrations.sql` | Seller integrations (encrypted keys), courier tracking, bill and prepaid payments, SMS queue, sheet sync snapshots |
| `migrate.py` | Applies unapplied migrations and records them in `schema_migrations` |

## Scripts
| Path | Purpose |
|---|---|
| `seed.py` | Demo Store (`/s/demo-store`, sign-in 0300 0000001 / PIN 1234) with 5 products; for local demos, never production |
| `scripts/demo.py` | A first-time seller from sign-up to a delivered order over HTTP (local servers only) |
| `simulate_courier.py` | Invents delivery outcomes for demos |
| `fake_order.py`, `chat_cli.py`, `smoke_test.py` | Older helpers: one order without AI, terminal chat, two orders through a real database |
| `scripts/eval_sales.py` | Scripted conversations sent to Gemini (costs API credits) |
| `scripts/evaluate_risk.py` | Scores `tests/addresses.csv` with the risk rules |
| `tools/pglite/server.mjs`, `package.json`, `package-lock.json` | Throwaway PostgreSQL (PGlite) for tests and `run.py --demo` |

## Tests (`tests/`, all `unittest`, offline)
| Path | Purpose |
|---|---|
| `__init__.py` | Safe test settings (no live database, AI, calls or couriers) |
| `pgtest.py` | Real-PostgreSQL harness: fresh schema per test, shared connection |
| `test_seller_flow.py` | End to end: sign-up → products → shop order → risk → link → ship → delivered; tenancy, lockout, prices, stock, paste chat, demo script |
| `test_products_admin.py` | Products and photos, AI-off import, settings, inbox, admin view, health check, `migrate.py` on an empty database |
| `test_importers.py` | Product list and chat parsers, AI guard rails, model fallback |
| `test_couriers.py` | Every courier adapter against recorded replies; polling, back-off, webhooks, labels, live switch |
| `test_payments.py` | JazzCash hash/return checks, Safepay flow and webhook signature, bill payments end to end with owner review |
| `test_prepaid_sms_sync.py` | Prepaid offer and payment rules, SMS queue/hours/opt-out, CSV and Google Sheets two-way sync, service-account JWT |
| `test_i18n.py` | Runs the page scripts in Node: every string exists in Roman Urdu, Urdu and English |
| `test_address_clean.py`, `test_actuarial_risk.py` | Address parser, city coverage, risk rules |
| `test_sales_agent.py`, `test_sales_order_flow.py` | AI sales chat: read-back, stock, prices, handoff, images |
| `test_web_gateway.py` | Pages and customer chat endpoints (fake database) |
| `test_deploy.py` | Behind a proxy: caller address for rate limits, link address on Render, secure cookie, `/api/admin/request-check` |
| `test_call_agent.py`, `test_call_providers.py`, `test_phone_crypto_twilio.py`, `test_worker_changed_address.py` | Confirmation dialogue, Twilio helpers, worker retries |
| `addresses.csv` | Address samples |

## Docs (`docs/`)
`DECISION_MEMO.md` (the decision), `HONESTY.md` (real vs sandboxed), `RUNBOOK.md`, `STATUS_MAP.md`, `OWNER_TODO.md`, `PROGRESS.md` (changelog), `CLEANUP_LOG.md` (what the cleanup removed), this file.
