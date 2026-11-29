# What is real, sandboxed, simulated, or not built (2026-11-29)

"Tested live" means run against the real service with real credentials. Everything else is tested with fakes, mocks, or a local throwaway database (PGlite).

## Real and tested end to end
| Part | How it was checked |
|---|---|
| Seller sign-up / login (phone + PIN), sessions, lockout | 133 automated tests on a real PostgreSQL (PGlite); clicked through in a browser at phone size |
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

## Integrations (round 2b): what each is built from
Every outside service sits behind an adapter with **fake** mode (recorded replies in `fixtures/`, no network; the default), **sandbox** mode where the provider publishes a test server, and **live** mode. Live mode is refused until the owner lists the provider in `COURIERS_LIVE` / `PAYMENTS_LIVE` (or sets `SMS_MODE=live` / `SHEETS_MODE=live`) after a test with real credentials. **None of these has been tested with real credentials.** The fixtures were written from the sources below, not captured from a live account; each fixture file names its source.

| Integration | Source of endpoints and fields (read 2026-11-29) | Works in fake mode | Not verified |
|---|---|---|---|
| **TCS** courier | TCS's official *API User Guide v1.0* (PDF on envio.tcscourier.com): auth, booking, cancel, label, tracking, status codes | Book, label (PDF), track, cancel, status mapping (OK = delivered, RO = returned) | GET calls with a JSON body as the manual shows (we also send query parameters); cancel field name read from PDF text |
| **Leopards** courier | Community clients `developifynet/leopardscod-php`, `ahid-technologies/leopards-courier` (official doc is inside the merchant portal only) | Book (with city lookup), slip link, track, cancel | City-list and tracking item field names, weight unit, status words, the push (webhook) payload |
| **PostEx** courier | apis.io mirror (paths, `token` header) + an excerpt of PostEx's partner guide V1.1 (create-order field names) + community README `cw-alihyder/post-ex` | Book, track | `cityName`, `items`, `orderType`; status words; no sandbox; no cancel or airway bill (paths unknown) |
| **Trax** (Sonic) | Community PR aligned to Trax's *Sonic API v2.0* document (battery-hub #15) | Track, airway bill (PDF) | Booking is off: the cities endpoint (needed for city ids) is unknown |
| **M&P** | Community client `hammadmajid/mulphilog` (WIP) | Book, track | Server address and tracking id must come from M&P; reply fields from a README |
| Courier **webhooks** | Leopards push named in the brief; no payload documented | A push only triggers a tracking re-check; its content decides nothing | Real push format |
| **JazzCash** hosted checkout | Official guide v4.2 refused every connection; form URLs and hash rule from community project `TehreemArbab/JazzCashMCP` | Full round trip through our stand-in page (`/pay/fake/jazzcash`), hash, amount and reference checks | Field formats (paisa, dates, `MWALLET`), hash case, response codes other than `000` |
| **Safepay** hosted checkout | Safepay docs (safepay-docs.netlify.app) + official SDK `getsafepay/node-core` (checkout URL) | Session, checkout redirect, reporter check, webhook signature (HMAC-SHA512) | `intent` value for PKR wallets; whether the signature covers the raw body |
| **Bill payments, manual** | Ours | Screenshot + reference, owner approves in `/admin` | — (no money moves until the owner sets `BILL_PAYMENTS=on` and `BILL_PAY_TO`) |
| **Prepaid link** (high-risk orders) | Ours; money goes to the seller's own wallet/bank or their own merchant keys | Offer, screenshot proof, seller check, hosted checkout, conversion and prepaid-vs-COD return rates | A fake or sandbox payment confirms the order but the courier still collects cash; only live or seller-checked payments ship with nothing to collect |
| **SMS** tracking link | SendPK's own pages: api.php (endpoint, parameters, `OK ID:` reply, error codes), price.php, sms-policy.php | Queue, 9am to 9pm sending, opt-out, 3 tries | Which SendPK route allows an order-shipped message with a link; template approval; PTA's 2009 spam regulations (not readable on pta.gov.pk) |
| **Google Sheets** two-way sync | Google's docs: service-account JWT flow, `values.get/update/clear` | Full merge against an in-app fake sheet; JWT signing tested | Never called Google with a real service account |
| **CSV** import/export | Ours | Preview, apply, formula guard on export | — |

## Sandboxed or simulated
| Part | What it does |
|---|---|
| Fake mode of every integration | Recorded replies from `fixtures/`; stand-in checkout pages at `/pay/fake/...` that say "TEST PAYMENT PAGE"; an in-app fake Google Sheet |
| `COURIER_PROVIDER=sandbox` | Fake tracking numbers `SBX-…`; used by tests and demos only, never shown to real sellers by default |
| `CALL_PROVIDER=fake` | Random or fixed confirmation results; tests and demos only |
| `simulate_courier.py` | Invents delivery outcomes for demos |
| `run.py --demo` | Throwaway local database with a demo shop (sign-in 0300 0000001 / PIN 1234). Never touches Supabase. Turns on bill payments and every integration in fake mode, with courier tracking checked every minute |

## Not built
- **WhatsApp / Instagram / Messenger inbox integration.** By design for now (no Meta approval, no per-message cost). Orders come from the shop link, the chat link, or a pasted chat.
- **Collecting the bill for real.** Built (manual screenshot flow, JazzCash, Safepay) but off: `BILL_PAYMENTS` is off by default and no merchant account exists yet.
- **Cross-seller fraud signals.** A phone's return history is per seller only, until a lawyer reviews sharing.
- **Confirmation timeout.** An unanswered link waits; the seller sees how long and decides.

## Numbers shown to sellers
- Results page: counts from the seller's own orders only. "Estimated saved" appears only after the seller enters their own cost per return, and is labeled as their estimate.
- Prices on the landing page and in the app (30 free shipped orders a month, then Rs 15 each, capped at Rs 5,000) are the decision memo's starting guess, not a tested price.
