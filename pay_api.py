"""Public endpoints for payments, tracking and webhooks (no sign-in).

- /pay/fake/{jazzcash,safepay}: stand-in checkout pages for fake mode (no money moves).
- /pay/return/... and /pay/cancel/...: where the payer comes back; results are verified
  with the provider (hash or reporter call) before anything is marked paid.
- /api/hooks/safepay: Safepay webhooks (signature checked, then confirmed with Safepay).
- /api/hooks/courier/{courier}/{token}: courier pushes; only a reason to re-check tracking.
- /api/confirm/{token}/prepaid/...: the customer's prepaid choice on the confirmation link.
- /api/track/{token}: the customer's tracking page data (no phone, no address).
"""
import html
import json
from urllib.parse import urlencode
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

import billpay
import courier_sync
import orders_service as osvc
import payments
import prepaid
from config import public_base_url
from deps import client_ip, get_db, rate_limit

router = APIRouter()


def _same_site(url: str, path_prefix: str) -> bool:
    return isinstance(url, str) and url.startswith(f"{public_base_url()}{path_prefix}")


def _page(title, body):
    return HTMLResponse(
        f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>{html.escape(title)}</title><link rel="stylesheet" href="/static/base.css"></head>
<body><main class="wrap"><div class="card stack"><p class="notice warn">TEST PAYMENT PAGE (fake mode). No money moves.</p>{body}</div></main></body></html>""",
        headers={"Cache-Control": "no-store"})


# ---------- fake checkout pages ----------
@router.post("/pay/fake/jazzcash")
async def fake_jazzcash(request: Request):
    form = {k: str(v) for k, v in (await request.form()).items()}
    from payments.jazzcash import JazzCash
    jc = JazzCash("fake", {})
    if not _same_site(form.get("pp_ReturnURL", ""), "/pay/return/jazzcash/"):
        raise HTTPException(status_code=400, detail="bad_return_url")
    choices = []
    for pay, label in ((True, "Pay (fake)"), (False, "Cancel")):
        try:
            reply = jc.fake_reply(form, pay)
        except payments.PaymentError:
            raise HTTPException(status_code=400, detail="form_changed")
        inputs = "".join(f'<input type="hidden" name="{html.escape(k)}" value="{html.escape(v)}">' for k, v in reply.items())
        choices.append(f'<form method="post" action="{html.escape(form["pp_ReturnURL"])}">{inputs}'
                       f'<button class="btn {"" if pay else "secondary"}">{label}</button></form>')
    amount = int(form.get("pp_Amount", "0") or 0) // 100
    return _page("JazzCash (fake)", f"<h1>JazzCash (fake)</h1><p>{html.escape(form.get('pp_Description', ''))}</p>"
                                    f"<p class='big'>Rs {amount:,}</p>{''.join(choices)}")


@router.get("/pay/fake/safepay")
def fake_safepay(tracker: str, redirect_url: str, cancel_url: str, environment: str = "sandbox"):
    if not (_same_site(redirect_url, "/pay/return/safepay/") and _same_site(cancel_url, "/pay/cancel/")):
        raise HTTPException(status_code=400, detail="bad_return_url")
    pay = f"/pay/fake/safepay/pay?{urlencode({'tracker': tracker, 'redirect_url': redirect_url})}"
    return _page("Safepay (fake)", f"<h1>Safepay (fake)</h1><p class='small muted'>{html.escape(tracker)}</p>"
                                   f"<form method='post' action='{html.escape(pay)}'><button class='btn'>Pay (fake)</button></form>"
                                   f"<a class='btn secondary' href='{html.escape(cancel_url)}'>Cancel</a>")


@router.post("/pay/fake/safepay/pay")
def fake_safepay_pay(tracker: str, redirect_url: str):
    if not _same_site(redirect_url, "/pay/return/safepay/"):
        raise HTTPException(status_code=400, detail="bad_return_url")
    from payments.safepay import Safepay
    Safepay("fake", {}).fake_pay(tracker)
    sep = "&" if "?" in redirect_url else "?"
    return RedirectResponse(f"{redirect_url}{sep}tracker={tracker}", status_code=303)


# ---------- returns ----------
def _service(kind):
    if kind == "bill":
        return billpay
    if kind == "order":
        return prepaid
    raise HTTPException(status_code=404, detail="not_found")


def _adapter(cur, kind, pay, transport=None):
    if kind == "bill":
        return payments.adapter(pay["method"], pay["mode"], {} if pay["mode"] == "fake" else
                                _owner_creds(pay["method"]), transport=transport)
    return prepaid.adapter_for(cur, pay, transport=transport)


def _owner_creds(method):
    import os
    if method == "jazzcash":
        return {"merchant_id": os.getenv("JAZZCASH_MERCHANT_ID", ""), "password": os.getenv("JAZZCASH_PASSWORD", ""),
                "integrity_salt": os.getenv("JAZZCASH_INTEGRITY_SALT", "")}
    return {"api_key": os.getenv("SAFEPAY_API_KEY", ""), "secret_key": os.getenv("SAFEPAY_SECRET_KEY", ""),
            "webhook_secret": os.getenv("SAFEPAY_WEBHOOK_SECRET", "")}


def _done(kind, status):
    return RedirectResponse(f"/paid?{urlencode({'k': kind, 'r': status})}", status_code=303)


def _amount(pay):
    return int(pay.get("amount_rs") or round(float(pay.get("amount") or 0)))


@router.post("/pay/return/jazzcash/{kind}/{payment_id}")
async def return_jazzcash(kind: str, payment_id: UUID, request: Request, conn=Depends(get_db)):
    rate_limit(f"pay-return:{client_ip(request)}", 30, 600)
    service = _service(kind)
    fields = {k: str(v) for k, v in (await request.form()).items()}
    cur = conn.cursor()
    try:
        pay = service.load(cur, payment_id)
        if not pay or pay["method"] != "jazzcash":
            raise HTTPException(status_code=404, detail="not_found")
        try:
            result = _adapter(cur, kind, pay).verify_return(fields, pay["provider_ref"], _amount(pay))
        except payments.PaymentError:
            result = payments.Result("failed", message="could not verify")
        pay = service.finish(cur, payment_id, result)
        conn.commit()
        return _done(kind, pay["status"])
    finally:
        cur.close()


@router.get("/pay/return/safepay/{kind}/{payment_id}")
def return_safepay(kind: str, payment_id: UUID, request: Request, tracker: str = "", conn=Depends(get_db)):
    rate_limit(f"pay-return:{client_ip(request)}", 30, 600)
    service = _service(kind)
    cur = conn.cursor()
    try:
        pay = service.load(cur, payment_id)
        if not pay or pay["method"] != "safepay" or (tracker and tracker != pay["provider_ref"]):
            raise HTTPException(status_code=404, detail="not_found")
        try:
            result = _adapter(cur, kind, pay).verify(pay["provider_ref"], _amount(pay))
        except payments.PaymentError:
            result = payments.Result("pending", message="could not verify yet")
        pay = service.finish(cur, payment_id, result)
        conn.commit()
        return _done(kind, pay["status"] if pay["status"] in ("paid", "failed") else "pending")
    finally:
        cur.close()


@router.get("/pay/cancel/{kind}/{payment_id}")
def cancel_payment(kind: str, payment_id: UUID, conn=Depends(get_db)):
    service = _service(kind)
    cur = conn.cursor()
    try:
        pay = service.load(cur, payment_id)
        if pay and pay["status"] == "started":
            service.finish(cur, payment_id, payments.Result("failed", message="cancelled by the payer"))
        conn.commit()
        return _done(kind, "cancelled")
    finally:
        cur.close()


# ---------- webhooks ----------
@router.post("/api/hooks/safepay")
async def safepay_webhook(request: Request, conn=Depends(get_db)):
    rate_limit(f"hook:{client_ip(request)}", 120, 600)
    raw = await request.body()
    try:
        event = json.loads(raw)
        tracker = str(((event.get("data") or {}).get("tracker")) or "")
    except (ValueError, AttributeError):
        raise HTTPException(status_code=400, detail="bad_body")
    cur = conn.cursor()
    try:
        for kind, table in (("bill", "bill_payments"), ("order", "prepaid_payments")):
            cur.execute(f"select id from {table} where provider_ref=%s and method='safepay'", (tracker,))
            row = cur.fetchone()
            if not row:
                continue
            service = _service(kind)
            pay = service.load(cur, row[0])
            secret = (_owner_creds("safepay") if kind == "bill"
                      else (prepaid.settings(cur, pay["seller_id"]) or {}).get("secrets", {})).get("webhook_secret", "")
            from payments.safepay import webhook_signature_ok
            if pay["mode"] != "fake" and not webhook_signature_ok(raw, request.headers.get("x-sfpy-signature", ""), secret):
                raise HTTPException(status_code=401, detail="bad_signature")
            result = _adapter(cur, kind, pay).verify(tracker, _amount(pay))   # never trust the push alone
            service.finish(cur, row[0], result)
            conn.commit()
            return {"ok": True}
        return {"ok": True, "unknown": True}
    finally:
        cur.close()


@router.post("/api/hooks/courier/{provider}/{token}")
async def courier_webhook(provider: str, token: str, request: Request, conn=Depends(get_db)):
    rate_limit(f"hook:{client_ip(request)}", 120, 600)
    raw = await request.body()
    if len(raw) > 512 * 1024:
        raise HTTPException(status_code=413, detail="too_large")
    try:
        payload = json.loads(raw) if raw.strip().startswith((b"{", b"[")) else dict((await request.form()).items())
    except ValueError:
        payload = {}
    cur = conn.cursor()
    try:
        seller_id = courier_sync.hook_lookup(cur, provider, token)
        if not seller_id:
            raise HTTPException(status_code=404, detail="not_found")
        checked = courier_sync.nudge(cur, seller_id, provider, payload)
        conn.commit()
        return {"ok": True, "checked": checked}
    finally:
        cur.close()


# ---------- prepaid on the confirmation link ----------
def _order_for_link(cur, token):
    from public_api import _link_session
    row = _link_session(cur, token)
    if not row:
        raise HTTPException(status_code=404, detail="link_not_found")
    if row[3] != "active":
        raise HTTPException(status_code=409, detail="link_closed")
    return row[1]


def _prepaid_error(exc):
    raise HTTPException(status_code=422 if exc.code in ("bad_image", "reference_required") else 409,
                        detail={"code": exc.code, **exc.detail})


@router.post("/api/confirm/{token}/prepaid/start")
def prepaid_start(token: str, request: Request, conn=Depends(get_db)):
    rate_limit(f"prepaid:{client_ip(request)}", 10, 600)
    cur = conn.cursor()
    try:
        order_id = _order_for_link(cur, token)
        try:
            start = prepaid.start_hosted(cur, order_id, public_base_url())
        except prepaid.PrepaidError as exc:
            conn.commit()
            _prepaid_error(exc)
        conn.commit()
        return start
    finally:
        cur.close()


@router.post("/api/confirm/{token}/prepaid/manual")
async def prepaid_manual(token: str, request: Request, reference: str = "", conn=Depends(get_db)):
    rate_limit(f"prepaid:{client_ip(request)}", 10, 600)
    data = await request.body()
    cur = conn.cursor()
    try:
        order_id = _order_for_link(cur, token)
        try:
            prepaid.submit_manual(cur, order_id, reference, data, request.headers.get("content-type", ""))
        except prepaid.PrepaidError as exc:
            conn.rollback()
            _prepaid_error(exc)
        conn.commit()
        return {"ok": True}
    finally:
        cur.close()


# ---------- customer tracking page ----------
def _order_for_track(cur, token):
    if not token or len(token) > 64:
        raise HTTPException(status_code=404, detail="not_found")
    cur.execute("select d.order_id from deliveries d where d.track_token_hash=%s", (osvc.token_hash(token),))
    row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="not_found")
    return row[0]


@router.get("/api/track/{token}")
def track_info(token: str, request: Request, conn=Depends(get_db)):
    rate_limit(f"track-page:{client_ip(request)}", 60, 600)
    cur = conn.cursor()
    try:
        order_id = _order_for_track(cur, token)
        cur.execute("select o.status,s.name,s.language,d.courier,d.tracking_no,d.courier_status,cu.no_sms "
                    "from orders o join sellers s on s.id=o.seller_id join deliveries d on d.order_id=o.id "
                    "join customers cu on cu.id=o.customer_id where o.id=%s", (order_id,))
        status, shop, language, courier, tracking, courier_status, no_sms = cur.fetchone()
        cur.execute("select raw_status, created_at from courier_events where order_id=%s order by created_at desc limit 20",
                    (order_id,))
        events = [{"status": s, "at": t.isoformat()} for s, t in cur.fetchall()]
        cur.execute("select p.name,p.name_ur,oi.qty from order_items oi join products p on p.id=oi.product_id "
                    "where oi.order_id=%s order by p.name", (order_id,))
        items = [{"name": n, "name_ur": nu, "qty": q} for n, nu, q in cur.fetchall()]
        return {"shop_name": shop, "language": language, "status": status, "ref": str(order_id)[:6].upper(),
                "courier": courier, "tracking_no": tracking, "courier_status": courier_status,
                "events": events, "items": items, "no_sms": no_sms}
    finally:
        cur.close()


@router.post("/api/track/{token}/no-sms")
def track_no_sms(token: str, request: Request, conn=Depends(get_db)):
    rate_limit(f"track-page:{client_ip(request)}", 60, 600)
    cur = conn.cursor()
    try:
        order_id = _order_for_track(cur, token)
        cur.execute("update customers set no_sms=true where id=(select customer_id from orders where id=%s)", (order_id,))
        cur.execute("update sms_messages set status='skipped', error='customer asked for no SMS' "
                    "where order_id=%s and status='queued'", (order_id,))
        conn.commit()
        return {"ok": True}
    finally:
        cur.close()
