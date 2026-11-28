# File map

One line per file: path, then purpose. Updated as the code changes. Generated files (`.venv/`, `__pycache__/`, `uploads/`) are not listed.

## Baseline (as found on 2026-11-29, before any code change)

### Root
| Path | Purpose |
|---|---|
| `README.md` | Setup, run commands, feature status, known limitations |
| `LICENSE` | MIT licence |
| `requirements.txt` | Python dependencies (unpinned; lists unused `streamlit`, misses `uvicorn`) |
| `.env.example` | Every environment variable name, no values |
| `.gitignore` | Ignores `.env`, venvs, caches, uploads, the old `uv/` venv |
| `codshield-finale.md` | Owner brief: instructions (Part A) and context (Part B) |

### Application
| Path | Purpose |
|---|---|
| `events.py` | Pydantic event models and the allowed order status transitions (`TRANSITIONS`) |
| `db.py` | PostgreSQL connection from `DATABASE_URL`; `save_event` (idempotent insert), `mark_done` |
| `worker.py` | Polls the `events` table, runs handlers, retries 3 times (10 s, 60 s) then marks failed |
| `handlers.py` | Sales agent, order creation, status guard `set_status()`, address cleaning, risk scoring, confirmation start, dispatch, delivery learning, staff handoff |
| `gateway.py` | Starts a conversation (customer upsert, phone hash and encryption) and saves inbound messages as events |
| `phone_crypto.py` | Pakistani phone normalisation and Fernet encryption (`PHONE_ENC_KEY`) |
| `llm.py` | Gemini client through Google's OpenAI-compatible endpoint; JSON parsing; logs token usage to `agent_runs` |
| `risk.py` | Rule-based return-risk score with reasons; customer-history credibility blend (constant 5 orders) |
| `address_clean.py` | Rule-based Pakistani address parser and quality score; uses `data/areas.csv` |
| `call_agent.py` | Provider-independent confirmation dialogue (opening, next turn, finish) |
| `call_providers/__init__.py` | Package marker |
| `call_providers/browser.py` | Prints a private browser-call link |
| `call_providers/twilio.py` | Twilio call start, webhook signature check, TwiML builder (mock-tested only) |
| `web_gateway.py` | FastAPI app: customer chat API, staff inbox/products/overview API, browser and Twilio call endpoints, product images |
| `web/chat.html` | Customer chat page |
| `web/staff.html` | Staff page (inbox, products, overview) |
| `web/call.html` | Browser confirmation-call page |
| `data/areas.csv` | Cities, areas and spellings used by the address cleaner |

### Database
| Path | Purpose |
|---|---|
| `db/schema.sql` | Base tables for an empty database (read from the live catalog 2026-11-25) |
| `migrations/002_call_sessions.sql` | `call_sessions` table |
| `migrations/003_address_cleaning.sql` | `addresses.address_flags` |
| `migrations/004_event_retries.sql` | Event retry columns; one external call per order attempt |
| `migrations/005_product_info_and_handoff.sql` | Product description/attributes/images, message media, conversation handoff mode |
| `migrate.py` | Applies unapplied migration files and records them in `schema_migrations` |

### Scripts
| Path | Purpose |
|---|---|
| `seed.py` | Creates "Demo Store" with 3 products |
| `fake_order.py` | Creates one order directly, no AI |
| `simulate_courier.py` | Invents delivery outcomes for dispatched orders |
| `smoke_test.py` | Two full orders through a real database (worker must be stopped) |
| `chat_cli.py` | Terminal chat against the worker |
| `scripts/eval_sales.py` | Scripted conversations sent to Gemini (costs API credits) |
| `scripts/evaluate_risk.py` | Scores `tests/addresses.csv` with the risk rules |

### Tests (all `unittest`, offline, database faked with in-memory cursors)
| Path | Purpose |
|---|---|
| `tests/test_actuarial_risk.py` | Credibility blend |
| `tests/test_address_clean.py` | Address parser and flags |
| `tests/test_call_agent.py` | Confirmation dialogue |
| `tests/test_call_providers.py` | Provider selection |
| `tests/test_phone_crypto_twilio.py` | Phone encryption, Twilio signature and TwiML |
| `tests/test_sales_agent.py` | Sales agent replies, read-back, handoff, images |
| `tests/test_sales_order_flow.py` | Order creation, stock, status transitions |
| `tests/test_web_gateway.py` | HTTP endpoints with a fake database |
| `tests/test_worker_changed_address.py` | Worker retries and changed-address confirmation |
| `tests/addresses.csv` | Address samples for tests and `evaluate_risk.py` |

### Removed in the cleanup (see `docs/CLEANUP_LOG.md`)
`AGENTS.md`, `CODShield_Complete_Study_Guide.pdf`, `.clinerules`, the `uv/` virtual environment, the outer `NVIDIA_Project` folder and its empty Chimera git repository.
