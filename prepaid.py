"""Prepaid option for high-risk orders, offered on the customer's confirmation page.

The money goes straight to the seller, never through us:
- manual: the seller's own wallet/bank details (their words in Settings); the customer
  pays, uploads a screenshot and the reference; the seller checks their account and taps
  "Payment received" (or "Not received").
- jazzcash / safepay: hosted checkout with the seller's OWN merchant keys.
A paid order is confirmed. Only money that really moved (a live hosted payment, or a
manual payment the seller checked) makes the order "prepaid", so the courier collects
nothing; fake and sandbox payments confirm the order in demos but the courier still
collects cash. Offers, payments and outcomes are counted for the results page.
"""
import secrets as pysecrets
from datetime import datetime, timedelta, timezone

import events as ev
import payments
import secretbox
from billpay import BillError, store_proof

PK = timezone(timedelta(hours=5))
WAITING = ("awaiting_confirmation", "needs_human")


class PrepaidError(BillError):
    pass


def settings(cur, seller_id):
    cur.execute("select provider,mode,config,secret_enc from seller_integrations "
                "where seller_id=%s and kind='prepaid' order by updated_at desc limit 1", (seller_id,))
    row = cur.fetchone()
    if not row:
        return None
    provider, mode, config, blob = row
    return {"provider": provider, "mode": mode, "config": config if isinstance(config, dict) else {},
            "secrets": secretbox.unseal(blob) if blob else {}}


def _order(cur, order_id, lock=False):
    cur.execute("select seller_id,status,risk_level,total_amount,payment_mode from orders where id=%s"
                + (" for update" if lock else ""), (order_id,))
    row = cur.fetchone()
    if not row:
        raise PrepaidError("not_found")
    return dict(zip(("seller_id", "status", "risk_level", "total", "payment_mode"), row))


def _paid_payment(cur, order_id):
    cur.execute("select id,method,mode from prepaid_payments where order_id=%s and status='paid'", (order_id,))
    return cur.fetchone()


def _eligible(order) -> bool:
    """Prepaid is offered only on high-risk orders still waiting for the customer."""
    return order["risk_level"] == "high" and order["status"] in WAITING


def offer(cur, order_id):
    """What the confirmation page offers this customer, or None. Records the offer once."""
    order = _order(cur, order_id)
    if not _eligible(order):
        return None
    conf = settings(cur, order["seller_id"])
    if not conf:
        return None
    cur.execute("insert into prepaid_offers (order_id,seller_id) values (%s,%s) on conflict do nothing",
                (order_id, order["seller_id"]))
    cur.execute("select status,method from prepaid_payments where order_id=%s order by created_at desc limit 1",
                (order_id,))
    last = cur.fetchone()
    return {"method": conf["provider"], "amount": str(order["total"]),
            "instructions": conf["config"].get("instructions", "") if conf["provider"] == "manual" else "",
            "test": conf["provider"] != "manual" and conf["mode"] != "live",
            "state": last[0] if last else None}


def submit_manual(cur, order_id, reference, data, content_type):
    order = _order(cur, order_id, lock=True)
    conf = settings(cur, order["seller_id"])
    if not conf or conf["provider"] != "manual" or not _eligible(order):
        raise PrepaidError("not_offered")
    if _paid_payment(cur, order_id):
        raise PrepaidError("already_paid")
    reference = " ".join((reference or "").split())[:80]
    if len(reference) < 4:
        raise PrepaidError("reference_required")
    proof = store_proof(cur, order["seller_id"], data, content_type)
    cur.execute("insert into prepaid_payments (order_id,seller_id,method,mode,status,amount,reference,proof_id) "
                "values (%s,%s,'manual','manual','submitted',%s,%s,%s) returning id",
                (order_id, order["seller_id"], order["total"], reference, proof))
    return cur.fetchone()[0]


def start_hosted(cur, order_id, base_url, transport=None):
    order = _order(cur, order_id, lock=True)
    conf = settings(cur, order["seller_id"])
    if not conf or conf["provider"] == "manual" or not _eligible(order):
        raise PrepaidError("not_offered")
    if _paid_payment(cur, order_id):
        raise PrepaidError("already_paid")
    try:
        adapter = payments.adapter(conf["provider"], conf["mode"], conf["secrets"], transport=transport)
    except payments.PaymentError as exc:
        raise PrepaidError("provider_error", reason=str(exc)[:160])
    amount = int(round(float(order["total"])))
    ref = f"P{datetime.now(PK).strftime('%y%m%d%H%M%S')}{pysecrets.token_hex(3).upper()}"
    cur.execute("insert into prepaid_payments (order_id,seller_id,method,mode,status,amount,provider_ref) "
                "values (%s,%s,%s,%s,'started',%s,%s) returning id",
                (order_id, order["seller_id"], conf["provider"], adapter.mode, order["total"], ref))
    payment_id = cur.fetchone()[0]
    try:
        start = adapter.start(ref, amount, f"Order {str(order_id)[:6].upper()}",
                              f"{base_url}/pay/return/{conf['provider']}/order/{payment_id}",
                              f"{base_url}/pay/cancel/order/{payment_id}")
    except payments.PaymentError as exc:
        cur.execute("update prepaid_payments set status='failed', updated_at=now() where id=%s", (payment_id,))
        raise PrepaidError("provider_error", reason=str(exc)[:160])
    if start.provider_ref and start.provider_ref != ref:
        cur.execute("update prepaid_payments set provider_ref=%s where id=%s", (start.provider_ref, payment_id))
    return {"kind": start.kind, "url": start.url, "fields": start.fields}


def load(cur, payment_id):
    cur.execute("select id,order_id,seller_id,method,mode,status,amount,provider_ref from prepaid_payments "
                "where id=%s for update", (payment_id,))
    row = cur.fetchone()
    return dict(zip(("id", "order_id", "seller_id", "method", "mode", "status", "amount", "provider_ref"), row)) if row else None


def adapter_for(cur, pay, transport=None):
    conf = settings(cur, pay["seller_id"]) or {}
    creds = conf.get("secrets", {}) if conf.get("provider") == pay["method"] else {}
    return payments.adapter(pay["method"], pay["mode"], creds, transport=transport)


def _mark_paid(cur, pay, provider_ref=None):
    from worker import handle_now
    cur.execute("update prepaid_payments set status='paid', provider_ref=coalesce(%s, provider_ref), "
                "updated_at=now() where id=%s", (provider_ref, pay["id"]))
    if payments.counts_as_money(pay["mode"], pay["method"]):
        cur.execute("update orders set payment_mode='prepaid', updated_at=now() where id=%s", (pay["order_id"],))
    order = _order(cur, pay["order_id"])
    if order["status"] in WAITING:
        handle_now(cur, ev.SellerDecision(
            seller_id=pay["seller_id"], correlation_id=pay["order_id"], order_id=pay["order_id"],
            decision="confirm", idempotency_key=f"sd-{pay['order_id']}-confirm"))


def finish(cur, payment_id, result: payments.Result):
    """Apply a verified hosted-checkout result once."""
    pay = load(cur, payment_id)
    if not pay or pay["status"] in ("paid", "rejected"):
        return pay
    if result.status == "paid":
        _mark_paid(cur, pay, result.provider_ref)
        pay["status"] = "paid"
    elif result.status == "failed":
        cur.execute("update prepaid_payments set status='failed', updated_at=now() where id=%s", (payment_id,))
        pay["status"] = "failed"
    return pay


def seller_decide(cur, seller_id, order_id, decision):
    """The seller checked their own account for a manual (screenshot) payment."""
    cur.execute("select id from prepaid_payments where order_id=%s and seller_id=%s and method='manual' "
                "and status='submitted' order by created_at desc limit 1", (order_id, seller_id))
    row = cur.fetchone()
    if not row:
        raise PrepaidError("nothing_to_check")
    pay = load(cur, row[0])
    if decision == "received":
        _mark_paid(cur, pay)
        return "paid"
    cur.execute("update prepaid_payments set status='rejected', updated_at=now() where id=%s", (pay["id"],))
    return "rejected"


def order_summary(cur, order_id):
    """For the seller's order card: the latest prepaid attempt, if any."""
    cur.execute("select method,mode,status,reference,proof_id,amount from prepaid_payments where order_id=%s "
                "order by created_at desc limit 1", (order_id,))
    row = cur.fetchone()
    if not row:
        return None
    method, mode, status, reference, proof, amount = row
    return {"method": method, "status": status, "reference": reference, "has_proof": proof is not None,
            "amount": str(amount), "test": not payments.counts_as_money(mode, method)}


def stats(cur, seller_id=None) -> dict:
    where, args = ("where seller_id=%s", (seller_id,)) if seller_id else ("", ())
    cur.execute(f"select count(*) from prepaid_offers {where}", args)
    offered = cur.fetchone()[0]
    cur.execute(f"select count(distinct order_id), count(distinct order_id) filter (where mode='live' or method='manual') "
                f"from prepaid_payments {where + (' and' if where else 'where')} status='paid'", args)
    paid, paid_real = cur.fetchone()
    cur.execute("select payment_mode, count(*) filter (where status='delivered'), "
                "count(*) filter (where status in ('returned','refused')) from orders "
                + ("where seller_id=%s " if seller_id else "") + "group by payment_mode", args)
    by_mode = {m: (d, r) for m, d, r in cur.fetchall()}

    def rate(mode):
        delivered, returned = by_mode.get(mode, (0, 0))
        done = delivered + returned
        return {"completed": done, "return_rate_pct": round(100 * returned / done, 1) if done else None}

    return {"offered": offered, "paid": paid, "paid_real": paid_real,
            "conversion_pct": round(100 * paid / offered, 1) if offered else None,
            "prepaid": rate("prepaid"), "cod": rate("cod")}
