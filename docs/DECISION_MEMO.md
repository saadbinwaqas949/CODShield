# Decision memo: what CODShield becomes (2026-11-29)

**Decision.** Stop building CODShield as a WhatsApp-API chatbot or a Shopify app. Build a **zero-setup COD order desk for Facebook, Instagram and WhatsApp sellers**: the seller signs up with a phone number and PIN, adds products (typed list, sheet, photo or voice note), and orders arrive three ways that need no Meta approval: a **shop order link** for the bio/page, an **AI order-chat link** in Urdu/Roman Urdu, and **paste a chat** (the AI turns a pasted conversation into an order). Every order is address-checked and risk-scored. Medium/high-risk orders get a **one-tap confirmation link** the seller forwards from their own WhatsApp (costs us nothing). One "Aaj ke orders" screen: approve, ship (courier booking), track outcomes. **Price: first 30 shipped orders a month free, then Rs 15 per shipped order, capped at Rs 5,000/month** (a guess to test). Why: every competitor found charges a subscription and needs WhatsApp Business API onboarding; this option has the lowest setup effort, near-zero variable cost and the fastest path to a first paid seller, and it reuses ~70% of the existing code. Its weakness is defensibility, so the 14-day test below decides whether it lives.

## Scores (1 = bad, 5 = good; risk: 5 = low risk)

| Option | Pay | Market | Margin | Time to ₨ | Setup | Result | Moat | Risk | Total |
|---|---|---|---|---|---|---|---|---|---|
| **A. Zero-setup order desk (links + paste + confirm link)** | 3 | 3 | 5 | 4 | 5 | 4 | 2 | 4 | **30** |
| B. WhatsApp-API AI order bot (Part B's hypothesis) | 3 | 3 | 3 | 2 | 2 | 3 | 1 | 2 | 19 |
| C. Shopify COD app | 3 | 2 | 4 | 3 | 4 | 3 | 1 | 3 | 23 |
| D. COD financing / risk-data partnership | 4 | 4 | 2 | 1 | 3 | 4 | 4 | 1 | 23 |
| E. Urdu voice/chat receptionist (clinics, schools) | 2 | 3 | 2 | 2 | 2 | 3 | 2 | 2 | 18 |
| F. House design / estimate tool | 3 | 2 | 3 | 2 | 3 | 2 | 2 | 3 | 20 |

## Evidence (fetched 2026-11-29; vendor pages are weak evidence)
- **Fact:** Pakistani WhatsApp AI order bots already sell at PKR 2,000–4,999/mo (AIWhatBot, aiwhatbot.com) and Rs 0–10,000/mo (ShopTalk AI, shoptalkai.app/pricing); Conversiq lists PKR 20,000 setup (bitsolmarketing.com). Willingness to pay exists at least as list prices; no traction data found. This kills "no one does this" (Part B §4) and lowers B's moat to 1.
- **Fact:** Shopify COD tools cost $2.99–19.99/mo (apps.shopify.com: confirmify, orderx, sazsol-whatsapp-engine, wasooli-cod-reconciliation); two apps Part B cited are delisted. Option C is a crowded, low-price niche.
- **Fact (third-party, conflicting):** WhatsApp API in Pakistan: $0.0473 per marketing message; utility $0.010–0.015; 1,000 free service messages/month (ezitech.org, techx.pk, aivastark.com). Option A avoids this cost: the seller sends the confirmation from their own WhatsApp.
- **Estimate:** COD return-to-origin 20–35% (DHL Pakistan guide, dhl.com; several blogs); one measured figure 27.5% over 11,193 parcels from 5 stores (kaarobarapp.com/research, vendor). A return costs the seller both-way shipping, so a confirmation step has value if it works. Savings claims to sellers will come only from their own measured data.
- **Estimate (weak):** 50,000–200,000 online sellers in Pakistan (markaz.app, connectedpakistan.pk; unsourced). PostEx alone reported 8,000 merchants in 2022 (brecorder.com/news/40194658).
- **Fact (conflicting):** Gemini 3.6 Flash $1.50/$7.50 per million tokens (input/output), or $0.75/$3.75 introductory to 31 Dec 2026; 3.5 Flash-Lite $0.30/$2.50 (apidog.com, cloud.google.com). Official page not confirmed.
- D needs a lending licence or a partner and capital; E needs telephony and carries PTA risk; F has unclear demand and structural liability. None can earn in 30 days with one laptop.

## Unit economics (estimates, PKR at ~Rs 280/$)
- Paste-to-order: 1 model call (~1.5k in, 0.3k out) ≈ $0.0045 ≈ **Rs 1.3** on 3.6 Flash.
- AI order chat: ~8 turns ≈ 16k in, 1.2k out ≈ Rs 9 on 3.6 Flash, **Rs 2.2** on Flash-Lite, per conversation. At a 50% conversion that is Rs 4–18 per order, so chat must default to the cheaper model, and the admin view tracks real cost per shipped order.
- Confirmation link, shop order link, courier booking API: Rs 0 to us. Hosting: free tiers to start (Render, Supabase).
- **Guess:** a 300-order/month seller pays (300 − 30) × 15 = Rs 4,050, near AIWhatBot Pro's list price, for more (risk, confirmation, courier, results). 1,000 such sellers ≈ Rs 4M/month.

## Key assumptions
1. Sellers will put a link in their bio/chats or paste chats instead of a notebook. 2. Customers will open a confirmation link from the seller's own WhatsApp. 3. Courier APIs (PostEx first) grant merchant tokens to small sellers. 4. Per-shipped-order pricing feels fairer than a subscription.

## What would make A fail, and the cheap check
- Sellers find it more work than their notebook → sit with 3 sellers for an hour; time per order must be under their current time.
- Customers ignore links → link open rate (we log opens) under 40% kills the confirmation idea.
- Couriers' own portals already confirm and book for free → ask each test seller what they use today.
- Copycats → acceptable short term; moat comes later from outcome data (with legal review) and courier integrations.

## Kill criteria (stop or pivot if, by day 14)
- Fewer than 4 of 10 test sellers still enter at least 5 orders/week in week 2.
- Median sign-up-to-first-order time above 10 minutes.
- Under 40% of sent confirmation links answered.
- No seller agrees to prepay Rs 500 of credit.
- Average variable cost above Rs 5 per shipped order.

## 14-day test plan
- Days 1–2: deploy (Render + Supabase), seed nothing real, recruit 10 sellers from the owner's own contacts and seller groups that allow posts (no unsolicited messages).
- Days 3–4: onboard each seller in person or on a call; log time to first order (the app records it).
- Days 5–11: sellers run every order through the app; we read the admin view daily (orders, links answered, cancellations before shipping, model cost).
- Days 12–14: delivery outcomes arrive; ask for Rs 500 prepaid credit; decide against the kill criteria. Write results into `docs/PROGRESS.md`.

Second choice if A dies: B (the same engine on the WhatsApp Cloud API inbox), only if sellers ask for it and Meta app review passes.
