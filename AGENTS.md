# CODShield project guide

## Project history and current state

This repository is the CODShield application inside the larger `NVIDIA_Project` workspace. The workspace previously contained a separate Chimera robot simulation (`chimera.sdf`, `chimera_world.sdf`, and `controller.py`); those files were removed in the workspace commit `3dcc64a` titled "Remove retired Chimera project files." Treat CODShield as the active project. Do not restore or extend Chimera unless the owner explicitly reopens that project.

The recorded CODShield history includes initial setup and architecture documentation, followed by adding the application project. The current application is a Python/FastAPI back office for Pakistani cash-on-delivery sellers. It has a browser chat and staff tools, PostgreSQL-backed event processing, a Gemini sales assistant, order and risk workflows, address cleanup, confirmation-call provider interfaces, and simulated courier outcomes. The README is the user-facing setup and feature reference; this file records agent guidance and project state.

Implemented components visible in the current tree include:

- Customer web chat and staff pages, including inbox handoff and product management.
- Event models, PostgreSQL persistence, worker dispatch, retries, and order-status transition checks.
- Sales/order flow that validates product prices and stock from the database.
- Rules-based address cleanup and risk assessment with stored reasons.
- Phone encryption for dialing and hashing for matching.
- Fake, browser, and Twilio confirmation-call provider paths; live provider behavior remains unverified.
- Demo seed/order/courier scripts and offline-oriented test coverage.
- Incremental migrations, with migration 005 needed for staff handoff and product information.

The workspace's current top-level Git history records removal of the retired Chimera files. The CODShield directory also has its own Git history. When describing completed work, distinguish recorded repository history and present code from proposed work; do not claim live integrations, production readiness, or test results without evidence.

CODShield is a Python back office for online sellers handling cash-on-delivery orders in Pakistan. Keep explanations beginner-friendly and changes focused.

## Product and architecture

- The customer uses the FastAPI web chat. WhatsApp is not implemented.
- The sales agent uses Gemini through `llm.py`. Gemini is the intended model provider going forward; keep model configuration and integration aligned with Gemini.
- PostgreSQL stores customers, products, orders, messages, events, and related records. `worker.py` processes pending events and `handlers.py` contains the event handlers and order orchestration.
- Events coordinate the workflow. Handlers can use domain helpers and call providers; do not describe the codebase as having no direct module calls.
- The courier is simulated. The default confirmation-call provider is fake; browser and Twilio implementations exist but are not verified live end to end.

## Important rules

- Only orchestrator logic in `handlers.py` should change order status, through `set_status()` and the allowed transitions in `events.py`.
- Prices and available stock must come from database rows, not model output or customer claims. The application validates and quotes orders before creating them.
- Use `%s` parameters for SQL values; do not interpolate values into SQL strings.
- Never commit `.env` or print credentials. Phone numbers are encrypted for dialing and hashed for matching. Keep `PHONE_ENC_KEY` and `HASH_SALT` stable and private.
- Do not run schema setup or migrations against a live database without understanding their effects.

## Base schema

`db/schema.sql` was rebuilt on 2026-11-25 from the live Supabase (PostgreSQL 17) catalog and replaces an earlier reconstruction. It covers the base tables only; migrations 002-005 add the rest. Schema plus migrations, applied to a throwaway PGlite (PostgreSQL 19) database, matched the live columns, constraints, indexes, enums, and row-security flags exactly. Use it only on an empty database. The live database already has migrations 002-005.

## Worker behavior

`worker.py` retries failed events up to three attempts total, with delays of 10 seconds and then 60 seconds. After the final failure it marks the event failed; a failed customer-message event also receives a technical-error reply. Keep documentation aligned with this behavior.

## Main files

- `events.py`: Pydantic event models and allowed order status transitions.
- `db.py`: PostgreSQL connection and event persistence helpers.
- `worker.py`: event polling, handler dispatch, retry and failure handling.
- `handlers.py`: sales agent, order lifecycle, risk orchestration, confirmation calls, delivery outcomes, staff handoff.
- `web_gateway.py`, `web/`: customer chat, staff pages, product tools, and call pages.
- `gateway.py`, `phone_crypto.py`: conversation intake and phone hashing/encryption.
- `llm.py`: Gemini client and JSON response parsing.
- `risk.py`, `address_clean.py`, `data/areas.csv`: rules-based risk assessment and address cleanup.
- `call_agent.py`, `call_providers/`: confirmation dialogue and fake, browser, and Twilio providers.
- `migrations/`, `migrate.py`: incremental database changes and migration runner.

## Known limitations

- `call_sessions` and `schema_migrations` have row security off in the live database, while Supabase's public API roles have grants on them.
- `confirmation_calls` has no unique rule on order and attempt, so `on conflict do nothing` in `call_agent.py` prevents no duplicates.
- `order_items` cannot store a size or other variant: the chat asks for a size, then drops it from the read-back and the order.
- Orders in `needs_human` have no staff action to confirm or cancel them.
- Gemini is the current and planned provider. Do not describe another provider as planned unless the project owner changes this decision.
- No WhatsApp or live courier integration; courier outcomes are simulated.
- Browser and Twilio call paths have mock coverage but have not been verified end to end against live services.
- Risk scoring and address cleanup are rules-based, not trained models or geocoding.
- Tests are offline and all run with `python -m unittest` (60 passed on 2026-11-25, Python 3.14, Windows).

## Suggested next steps

These are recommendations based on the current code and documentation, not completed work. Start with the first items before adding new product features:

1. **Baseline (partly done 2026-11-25).** The sales-agent tests now use unittest and run with the rest. Still open: the run used the existing `uv/` environment, not a clean install.
2. **Database setup (mostly done 2026-11-25).** Schema and migrations verified on a throwaway database; see Base schema. `seed.py` and `smoke_test.py` also passed there. Still open: a backup and rollback approach before live changes.
3. **End-to-end demo (partly done 2026-11-25).** One Roman Urdu order ran on the live Supabase database: browser chat, gemini-3.6-flash, order, low risk (0.23), dispatch, and a delivered result saved directly for that order. The fake confirmation call passed on the throwaway database. Still open: staff handoff, refused or cancelled orders, and `simulate_courier.py`.
4. **Close the operational security gaps before deployment.** Replace the shared staff token with authenticated staff accounts and access controls; review rate limiting, secret handling, logging/PII exposure, and phone-key rotation/recovery. Do not expose the demo publicly until these controls are addressed.
5. **Validate integrations independently.** If live calls are a priority, run a controlled browser-provider and Twilio end-to-end check with test credentials and a test phone, including Urdu voice behavior and failure handling. Keep the simulated courier clearly identified until a real courier integration exists.
6. **Choose one product expansion after the baseline is stable.** Candidate work already identified in the README includes WhatsApp intake, real courier tracking, cross-seller fraud signals, Urdu voice ordering, and historical replay/evaluation. Select based on seller needs and data/privacy constraints; do not imply any is already implemented.

For every completed step, update this section or the README with what was actually verified, the environment used, and remaining limitations. Keep suggestions labeled as suggestions until implemented and verified.
