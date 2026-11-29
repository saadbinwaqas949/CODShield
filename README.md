# CODShield

An order desk for Pakistani sellers who sell on Facebook, Instagram and WhatsApp and get paid cash on delivery. In Roman Urdu, Urdu and simple English, built for a phone. Couriers (TCS, Leopards, PostEx, Trax, M&P), JazzCash/Safepay payments, SMS tracking links and Google Sheets/CSV sync sit behind adapters that run in fake mode until each is tested with real credentials (`docs/HONESTY.md`).

- **Orders come in three ways, none needing Meta approval:** a shop link customers order from, an AI chat link that answers questions and takes orders, or the seller pastes a WhatsApp chat and the app turns it into an order.
- **Every order is checked:** the address is cleaned and the order gets a return-risk score with reasons. Prices and stock always come from the seller's own product list, never from the AI or the customer.
- **Risky orders get confirmed:** the seller taps one button and sends a confirmation link from their own WhatsApp; the customer confirms, cancels, or corrects the address.
- **"Aaj ke orders":** one screen to confirm, ship (one tap, or all ready orders at once), and mark delivered or returned.
- **Results from the seller's own data:** return rate, orders cancelled before shipping, link open rates. No invented savings.
- **Price:** first 30 shipped orders a month free, then Rs 15 per shipped order, never more than Rs 5,000 a month (a starting guess, see `docs/DECISION_MEMO.md`).

Why this shape: `docs/DECISION_MEMO.md`. What is real, sandboxed or not built: `docs/HONESTY.md`.

## Try it in two minutes (no database or keys needed)

Needs Python 3.14 (the tested version) and Node.js 20+ (only for the local demo database and tests).

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
cd tools\pglite; npm ci; cd ..\..
.venv\Scripts\python run.py --demo
```

Open http://127.0.0.1:8000 — landing page; `/app` — seller app (sign up, or use the demo shop: 0300 0000001, PIN 1234); `/s/demo-store` — the demo shop's customer page. In a second terminal, `.venv\Scripts\python scripts\demo.py` walks a new seller from sign-up to a delivered order.

`--demo` uses a throwaway local database and switches AI off; add `--ai` to use your Gemini key.

## Run against Supabase (or any PostgreSQL)

```powershell
Copy-Item .env.example .env      # fill in DATABASE_URL, HASH_SALT, PHONE_ENC_KEY, ADMIN_ACCESS_TOKEN, PUBLIC_BASE_URL
.venv\Scripts\python migrate.py  # builds an empty database from db/schema.sql, then applies migrations/
.venv\Scripts\python run.py      # web server + event worker
```

`.env.example` explains every setting and how to generate each secret. Never commit `.env`.

## Pages

| Path | Who | What |
|---|---|---|
| `/` | everyone | Landing page with the full price and what we do not do |
| `/app` | seller | Sign-up/login, orders, new order (paste chat or type), products (type, sheet, photo, voice note), links, settings, pricing and usage, results, AI chat inbox |
| `/s/<shop>` | customer | Pick items, give name/phone/address, check the read-back, confirm |
| `/s/<shop>/chat` | customer | AI chat in Urdu, Roman Urdu or English |
| `/c/<token>` | customer | Confirm, cancel, or correct the address of an order |
| `/admin` | us | Every shop's usage, bill, link rates and AI cost (needs `ADMIN_ACCESS_TOKEN`; shows no customer data) |
| `/healthz` | ops | Health check with a database round trip |

## How it works

```
shop link / chat link / pasted chat ──> order (prices and stock from locked DB rows)
        │
        v
 events table (PostgreSQL) ──> worker: address cleaner ─> risk score ─┬─ low ──> ready to ship
                                                                       └─ medium/high ──> confirmation link
seller taps Ship ──> courier (manual by default) ──> dispatched ──> billing meter (once per order)
seller taps Delivered / Returned ──> outcome ──> per-seller phone history ──> next risk score
```

- Order status only moves along `events.TRANSITIONS`, and only `handlers.set_status()` changes it (`docs/STATUS_MAP.md`).
- Seller taps (Ship, Confirm, Cancel, Delivered) run their handlers immediately in the same request; everything else goes through the worker, which retries 3 times (10 s, 60 s).
- Phones are stored encrypted (Fernet, `PHONE_ENC_KEY`) and hashed with a secret salt (`HASH_SALT`, required). PINs are scrypt hashes; confirmation-link and session tokens are stored only as SHA-256.
- Gemini (`gemini-3.5-flash-lite` by default) is used for the AI chat and for reading pasted chats, price-list photos and voice notes. Without a key, chat parsing and typed/sheet product lists still work with rules.

## Front end

Plain HTML with one small script per page (`web/`), no build step and no web fonts: it loads fast on a low-end phone and needs no toolchain on the shared laptop. Urdu is right-to-left; every tap target is at least 52 px.

## Tests

```powershell
.venv\Scripts\python -m unittest
```

91 tests, offline. Most run against a real PostgreSQL started from `tools/pglite` (PGlite, Postgres compiled to WebAssembly), rebuilt from `db/schema.sql` + `migrations/` for every test; they skip if Node.js packages are missing. GitHub Actions runs the same suite on every push. No test touches Supabase, Gemini, Twilio or a courier.

## Docs

| File | What |
|---|---|
| `codshield-finale.md` | The owner's brief and verified context |
| `docs/DECISION_MEMO.md` | What CODShield became and why, kill criteria, 14-day test plan |
| `docs/HONESTY.md` | What is real, tested live, sandboxed, or not built |
| `docs/RUNBOOK.md` | Run, deploy, migrate, secrets, what to do when something breaks |
| `docs/STATUS_MAP.md` | Order statuses and the change log of the map |
| `docs/OWNER_TODO.md` | Things only the owner can do |
| `docs/FILE_MAP.md` | Every file and what it is for |
| `docs/PROGRESS.md` | Changelog |

## Known limitations

- No courier API booking or tracking yet: sellers book with their own courier and tap Ship / Delivered / Returned.
- No payment collection: the bill is metered and shown, nothing is charged.
- Address areas are known for Lahore, Karachi, Islamabad and Rawalpindi only; 55 more cities are recognized by name.
- Risk scoring is simple rules, not a trained model; a phone's return history is kept per seller.
- Twilio calls and voice-note import are not tested live.
- The in-memory rate limiter assumes one web instance.

## License

MIT. See `LICENSE`.
