# Needs the owner

One line each; the app works without them (fake, sandbox or manual modes cover the gap).

- [ ] **Hosting (local for now, your call on 2026-11-29):** Render's free plan needs a card on the account (a $1 check Render says it does not charge). With a card, follow `docs/RUNBOOK.md` "Deploy": paste the five values from `.env`. No-card hosts did not work (`docs/HONESTY.md`).
- [ ] **Back4app test app:** delete the `CODShield` app in your Back4app account (Containers → app → Settings). Its free address already expired, but the container may still be running against Supabase.
- [ ] **Render plan:** the free instance sleeps after 15 idle minutes and takes about a minute to wake; switch to a paid instance before real sellers rely on it (your money, your call).
- [ ] **Domain:** buy a short domain for shop links (for example a `.pk` name); point it at Render.
- [ ] **Admin token:** `ADMIN_ACCESS_TOKEN` is in your local `.env`; keep it private and use it at `/admin`.
- [ ] **Back up `.env` secrets** (`PHONE_ENC_KEY`, `HASH_SALT`) in a password manager. Losing `PHONE_ENC_KEY` makes saved customer numbers unreadable; changing `HASH_SALT` breaks customer matching.
- [ ] **Unused secret:** `STAFF_ACCESS_TOKEN` in `.env` belonged to the removed staff page; delete it.
- [ ] **14-day seller test** (`docs/DECISION_MEMO.md`): recruit 10 sellers from your own contacts; only you can message them.
- [ ] **Collecting money:** choose how sellers pay (JazzCash / Easypaisa merchant or bank transfer) and open the merchant account; the bill is already metered.
- [ ] **Price check:** Rs 15 per shipped order after 30 free, capped at Rs 5,000, is a guess. Ask test sellers before charging anyone.
- [ ] **PostEx:** open a PostEx merchant account, get the API token and their official create-order field list; then the adapter can be finished and tested with one real parcel.
- [ ] **Twilio (optional):** only if sellers ask for automatic calls. Needs a paid account and a test with your own phone first.
- [ ] **Lawyer:** (1) sharing a customer's return history between sellers; (2) storing customer phones and addresses for sellers (PECA; Pakistan's data-protection bill status); (3) terms of service and privacy notice before the first paying seller. Not legal advice from us.
- [ ] **Gemini billing:** watch AI cost per shipped order in `/admin` (`render.yaml` sets Flash-Lite's paid price as read on 2026-11-29: $0.30 in / $2.50 out per million tokens; recheck it when Google changes prices); kill criterion is above Rs 5 per shipped order.
- [ ] **Supabase plan:** check the free tier's current limits on supabase.com/pricing (inactive free projects can be paused; database size is capped). Product photos are stored in the database (the app shrinks them to about 50–150 KB each). Upgrade before real traffic.
