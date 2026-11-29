# What is real, sandboxed, simulated, or not built (2026-11-29)

"Tested live" means run against the real service with real credentials. Everything else is tested with fakes, mocks, or a local throwaway database (PGlite).

## Real and tested end to end
| Part | How it was checked |
|---|---|
| Seller sign-up / login (phone + PIN), sessions, lockout | 91 automated tests on a real PostgreSQL (PGlite); clicked through in a browser at phone size |
| Shop order link, read-back, price-change re-confirm, stock checks | Same |
| Confirmation link (customer confirms / cancels / changes address) | Same. The **seller** sends it from their own WhatsApp via a `wa.me` link; we send nothing ourselves |
| Address cleaning and risk scoring | Rule-based (`address_clean.py`, `risk.py`). Known areas for Lahore, Karachi, Islamabad, Rawalpindi; 59 cities recognized by name |
| Ship (manual courier), Delivered / Returned, billing meter, results page | Automated tests and browser walk-through |
| Supabase database | Migrations applied to the live project (see `docs/PROGRESS.md`); row security on every table |

## Real, tested live with the real Gemini key (made-up data only)
| Part | Result on 2026-11-29 |
|---|---|
| Pasted-chat parsing | Correct name, phone, address and items from a Roman Urdu chat, about 1 s (model `gemini-3.5-flash-lite`) |
| Price-list **photo** import | 4 of 4 products with exact prices, including an Urdu-script line, 1.8 s |
| AI sales chat on a shop's chat link | Answered in Roman Urdu, read back the database price, placed the order after "haan", about 2 s per reply |
| Model availability | `gemini-3.6/3.7/3.8-flash` returned 503 "high demand" or timed out that day; Flash-Lite is the default, with one fallback |

## Built, but NOT tested live
| Part | Status |
|---|---|
| **Voice-note** product import | Code path is the same as photo import (Gemini audio). Never run with real audio. Browser recordings are `audio/webm` or `audio/ogg`; whether Gemini accepts webm is unverified |
| Twilio confirmation calls (`confirm_method = call`) | Mock-tested only. Never dialed a real phone. Urdu voice quality unknown. Off unless all Twilio settings are present |
| Browser "call" page (`/call/<token>`) | Older demo path, mock-tested only |
| Docker image | Built and run by GitHub's `image` job on each push (PORT=10000 like Render, empty PostgreSQL 17, seller walked from sign-up to delivered inside it). Not built on the laptop (no Docker there) |
| Render deploy | `render.yaml` checked against Render's Blueprint docs; **not deployed**. On 2026-11-29 Render asked for a card even for the free plan, and the owner chose to stay local |
| Back4app Containers (free, no card) | Tried 2026-11-29: built from GitHub, reached Supabase, used 69 MB. Not usable: the free address "will be live for 60 minutes" (Back4app's dashboard), and each database query took about 460 ms (app in the US, database in Singapore) |
| Other no-card hosts | Checked on their own pages, not tried: Koyeb and Northflank need a card; Zeabur's free services sleep and its region and domain rules are unclear; Leapcell's free tier cannot keep a background worker running |
| Caller address behind Render's proxy | Assumed: the proxy appends to `X-Forwarded-For` (Render's docs do not say). Check once after deploy with `/api/admin/request-check` (`docs/RUNBOOK.md`) |
| GitHub Actions CI | Runs the offline tests and the image job on every push |

## Sandboxed or simulated
| Part | What it does |
|---|---|
| `COURIER_PROVIDER=sandbox` | Fake tracking numbers `SBX-…`; used by tests and demos only, never shown to real sellers by default |
| `CALL_PROVIDER=fake` | Random or fixed confirmation results; tests and demos only |
| `simulate_courier.py` | Invents delivery outcomes for demos |
| `run.py --demo` | Throwaway local database with a demo shop (sign-in 0300 0000001 / PIN 1234). Never touches Supabase |

## Not built
- **Courier booking through an API.** Sellers book with their own courier and tap Ship (they may type the tracking number). `couriers/postex.py` holds only the verified endpoint facts and refuses to book: PostEx's create-order fields are not public.
- **Courier tracking updates.** Delivery results come from the seller's tap.
- **WhatsApp / Instagram / Messenger inbox integration.** By design for now (no Meta approval, no per-message cost). Orders come from the shop link, the chat link, or a pasted chat.
- **Payments / collecting the bill.** The meter counts shipped orders and shows the bill; nothing is charged.
- **Cross-seller fraud signals.** A phone's return history is per seller only, until a lawyer reviews sharing.
- **Confirmation timeout.** An unanswered link waits; the seller sees how long and decides.

## Numbers shown to sellers
- Results page: counts from the seller's own orders only. "Estimated saved" appears only after the seller enters their own cost per return, and is labeled as their estimate.
- Prices on the landing page and in the app (30 free shipped orders a month, then Rs 15 each, capped at Rs 5,000) are the decision memo's starting guess, not a tested price.
