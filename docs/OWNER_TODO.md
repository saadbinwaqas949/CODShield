# Needs the owner

One line each; the app works without them (fake, sandbox or manual modes cover the gap).

- [ ] **Deploy:** create (or give access to) a Render account, connect the GitHub repo, set the secrets listed in `render.yaml` (copy from `.env`), and set `PUBLIC_BASE_URL` to the site address. Links shared with customers use that address.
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
- [ ] **Gemini billing:** watch AI cost per shipped order in `/admin` (needs `GEMINI_INPUT_USD_PER_MILLION` / `GEMINI_OUTPUT_USD_PER_MILLION` set to Google's current Flash-Lite prices); kill criterion is above Rs 5 per shipped order.
- [ ] **Supabase plan:** check the free tier's current limits on supabase.com/pricing (inactive free projects can be paused; database size is capped). Product photos are stored in the database (the app shrinks them to about 50–150 KB each). Upgrade before real traffic.
