"""Sellers paying their monthly CODShield bill.

Off until the owner decides to collect money: BILL_PAYMENTS=on. Then, per method:
- manual (first): the seller pays to the account in BILL_PAY_TO (the owner's wallet or
  bank details) and uploads a screenshot plus the transaction reference; the owner
  checks it in /admin and approves or rejects it.
- jazzcash / safepay: hosted checkout with our merchant account (JAZZCASH_MODE /
  SAFEPAY_MODE and their keys, payments/__init__.py). Shown only when configured.
A month can be paid once it has ended; the amount is always recomputed from the
billing meter, never taken from the browser.
"""
import os
import secrets as pysecrets
from datetime import datetime, timedelta, timezone

import billing
import payments

PK = timezone(timedelta(hours=5))
MAX_PROOF_BYTES = 3 * 1024 * 1024
IMAGE_TYPES = {"image/jpeg": b"\xff\xd8\xff", "image/png": b"\x89PNG", "image/webp": b"RIFF"}


class BillError(RuntimeError):
    def __init__(self, code, **detail):
        super().__init__(code)
        self.code = code
        self.detail = detail


def enabled() -> bool:
    return os.getenv("BILL_PAYMENTS", "off").strip().lower() == "on"


def methods() -> list[str]:
    out = []
    if os.getenv("BILL_PAY_TO", "").strip():
        out.append("manual")
    if os.getenv("JAZZCASH_MODE", "").strip():
        out.append("jazzcash")
    if os.getenv("SAFEPAY_MODE", "").strip():
        out.append("safepay")
    return out


def this_month() -> str:
    return datetime.now(PK).strftime("%Y-%m")


def month_bill(cur, seller_id, month) -> int:
    cur.execute("select count(*) from billing_events where seller_id=%s and "
                "to_char(date_trunc('month', timezone(%s, created_at)), 'YYYY-MM') = %s",
                (seller_id, billing.TZ, month))
    return billing.bill_for(cur.fetchone()[0])


def bills(cur, seller_id) -> list[dict]:
    """Every month with a bill, newest first, with how it stands."""
    out = []
    for row in billing.history(cur, seller_id, months=12):
        if row["bill_rs"] <= 0:
            continue
        cur.execute("select id,method,mode,status,created_at,review_note from bill_payments "
                    "where seller_id=%s and month=%s order by created_at desc", (seller_id, row["month"]))
        attempts = cur.fetchall()
        paid = next((a for a in attempts if a[3] == "paid" and payments.counts_as_money(a[2], a[1])), None)
        test_paid = next((a for a in attempts if a[3] == "paid"), None)
        latest = attempts[0] if attempts else None
        state = ("paid" if paid else "submitted" if latest and latest[3] == "submitted"
                 else "open" if row["month"] < this_month() else "running")
        out.append({**row, "state": state, "test_payment": bool(test_paid and not paid),
                    "last": {"method": latest[1], "status": latest[3], "note": latest[5]} if latest else None})
    return out


def _payable(cur, seller_id, month) -> int:
    if not enabled():
        raise BillError("payments_off")
    if not (len(month) == 7 and month[4] == "-" and month < this_month()):
        raise BillError("month_not_closed")
    amount = month_bill(cur, seller_id, month)
    if amount <= 0:
        raise BillError("nothing_to_pay")
    cur.execute("select method,mode from bill_payments where seller_id=%s and month=%s and status='paid'",
                (seller_id, month))
    if any(payments.counts_as_money(mode, method) for method, mode in cur.fetchall()):
        raise BillError("already_paid")
    return amount


def store_proof(cur, seller_id, data: bytes, content_type: str):
    content_type = (content_type or "").split(";")[0].strip().lower()
    magic = IMAGE_TYPES.get(content_type)
    if not data or len(data) > MAX_PROOF_BYTES or not magic or not data.startswith(magic):
        raise BillError("bad_image")
    cur.execute("insert into payment_proofs (seller_id,content_type,data) values (%s,%s,%s) returning id",
                (seller_id, content_type, data))
    return cur.fetchone()[0]


def submit_manual(cur, seller_id, month, reference, data, content_type):
    if "manual" not in methods():
        raise BillError("method_off")
    amount = _payable(cur, seller_id, month)
    reference = " ".join((reference or "").split())[:80]
    if len(reference) < 4:
        raise BillError("reference_required")
    cur.execute("select 1 from bill_payments where seller_id=%s and month=%s and status='submitted'",
                (seller_id, month))
    if cur.fetchone():
        raise BillError("already_submitted")
    proof = store_proof(cur, seller_id, data, content_type)
    cur.execute("insert into bill_payments (seller_id,month,amount_rs,method,mode,status,reference,proof_id) "
                "values (%s,%s,%s,'manual','manual','submitted',%s,%s) returning id",
                (seller_id, month, amount, reference, proof))
    return cur.fetchone()[0]


def start_hosted(cur, seller_id, month, method, base_url, transport=None):
    if method not in methods() or method == "manual":
        raise BillError("method_off")
    amount = _payable(cur, seller_id, month)
    try:
        adapter = payments.owner_adapter(method, transport=transport)
    except payments.PaymentError as exc:
        raise BillError("provider_error", reason=str(exc)[:160])
    ref = f"B{datetime.now(PK).strftime('%y%m%d%H%M%S')}{pysecrets.token_hex(3).upper()}"
    cur.execute("insert into bill_payments (seller_id,month,amount_rs,method,mode,status,provider_ref) "
                "values (%s,%s,%s,%s,%s,'started',%s) returning id",
                (seller_id, month, amount, method, adapter.mode, ref))
    payment_id = cur.fetchone()[0]
    try:
        start = adapter.start(ref, amount, f"CODShield bill {month}",
                              f"{base_url}/pay/return/{method}/bill/{payment_id}",
                              f"{base_url}/pay/cancel/bill/{payment_id}")
    except payments.PaymentError as exc:
        cur.execute("update bill_payments set status='failed', review_note=%s, updated_at=now() where id=%s",
                    (str(exc)[:160], payment_id))
        raise BillError("provider_error", reason=str(exc)[:160])
    if start.provider_ref and start.provider_ref != ref:
        cur.execute("update bill_payments set provider_ref=%s where id=%s", (start.provider_ref, payment_id))
    return {"kind": start.kind, "url": start.url, "fields": start.fields}


def load(cur, payment_id):
    cur.execute("select id,seller_id,month,amount_rs,method,mode,status,provider_ref from bill_payments "
                "where id=%s for update", (payment_id,))
    row = cur.fetchone()
    if not row:
        return None
    keys = ("id", "seller_id", "month", "amount_rs", "method", "mode", "status", "provider_ref")
    return dict(zip(keys, row))


def finish(cur, payment_id, result: payments.Result):
    """Apply a verified provider result once."""
    pay = load(cur, payment_id)
    if not pay or pay["status"] in ("paid", "rejected"):
        return pay
    status = {"paid": "paid", "failed": "failed"}.get(result.status, pay["status"])
    cur.execute("update bill_payments set status=%s, review_note=%s, updated_at=now() where id=%s",
                (status, result.message[:160] or None, payment_id))
    pay["status"] = status
    return pay


def review(cur, payment_id, decision, note=""):
    """Owner decision on a manual (screenshot) payment."""
    pay = load(cur, payment_id)
    if not pay:
        raise BillError("not_found")
    if pay["method"] != "manual" or pay["status"] != "submitted":
        raise BillError("not_reviewable")
    status = "paid" if decision == "approve" else "rejected"
    cur.execute("update bill_payments set status=%s, review_note=%s, updated_at=now() where id=%s",
                (status, (note or "")[:200] or None, payment_id))
    return status
