"""SMS tracking link after a parcel ships, through one provider: SendPK (sendpk.com).

Why SendPK: of the Pakistani SMS providers checked on 2026-11-29 it was the only one
publishing both an API page and prices (sendpk.com/api.php, /price.php, /sms-policy.php):
- POST/GET https://sendpk.com/api/sms.php with api_key, sender, mobile (923001234567),
  message (a JSON object of template variables) and template_id. "Free text in message
  is no longer accepted": every SMS uses a template SendPK approved, with #variables#.
- Success reply "OK ID:29346"; failures are numeric codes (1 key invalid, 2 key empty,
  4 sender empty, 5 recipient empty, 6 message empty, 7 invalid recipient, 8 no credit,
  9 rejected, 12 rejected with reason).
- Price: Branded (own sender name) Rs 3.80-3.90 per SMS in Rs 10,000+ packages plus a
  Rs 5,000 mask fee and Rs 5,000 a year; Semi Branded Rs 4.00-4.10 (Rs 1,000+). GST not stated.
- Links only to domains you own (sms-policy.php). Which SendPK route allows an
  order-shipped message with a link is unclear on their pages; the owner must confirm in
  writing and get the template approved before live mode (docs/OWNER_TODO.md).
PTA's 2009 spam regulations could not be read on pta.gov.pk; they are on the lawyer list.

Our rules: a seller switches it on (off by default); one SMS per order; never to a
customer who asked for no SMS; sent only 09:00-21:00 Pakistan time (queued otherwise);
three tries at most. The phone number and the text are not stored or logged.
Modes: SMS_MODE=fake (default, recorded reply, nothing sent) or live (needs
SENDPK_API_KEY, SENDPK_SENDER and SENDPK_TEMPLATE_ID).
"""
import json
import os
import re
from datetime import datetime, timedelta, timezone

import httpclient
import replay

PK = timezone(timedelta(hours=5))   # Pakistan has no daylight saving
MAX_ATTEMPTS = 3
URL = "https://sendpk.com/api/sms.php"


class SmsError(RuntimeError):
    pass


def mode() -> str:
    return "live" if os.getenv("SMS_MODE", "fake").strip().lower() == "live" else "fake"


def within_hours(now=None) -> bool:
    now = (now or datetime.now(timezone.utc)).astimezone(PK)
    return 9 <= now.hour < 21


class SendPK:
    name = "sendpk"

    def __init__(self, mode_="fake", transport=None):
        self.mode = mode_
        self.transport = transport or (replay.transport("sendpk", digits=6) if mode_ == "fake" else None)
        if mode_ == "live":
            missing = [k for k in ("SENDPK_API_KEY", "SENDPK_SENDER", "SENDPK_TEMPLATE_ID") if not os.getenv(k)]
            if missing:
                raise SmsError("SMS live mode needs " + ", ".join(missing))

    def send(self, mobile_e164: str, variables: dict) -> str:
        mobile = re.sub(r"\D", "", mobile_e164 or "")
        if not (mobile.startswith("92") and len(mobile) == 12):
            raise SmsError("not a Pakistani mobile number")
        form = {
            "api_key": os.getenv("SENDPK_API_KEY", "fake-key"),
            "sender": os.getenv("SENDPK_SENDER", "CODShield"),
            "mobile": mobile,
            "message": json.dumps(variables, ensure_ascii=False),
            "template_id": os.getenv("SENDPK_TEMPLATE_ID", "fake-template"),
        }
        try:
            response = httpclient.call("POST", URL, transport=self.transport, data=form, retries=0, timeout=15)
        except httpclient.IntegrationError as exc:
            raise SmsError(f"SendPK: {exc}") from exc
        text = response.text.strip()
        match = re.match(r"OK\s*ID\s*:\s*(\S+)", text, re.I)
        if response.status_code != 200 or not match:
            raise SmsError(f"SendPK refused it (reply {text[:20]!r})")
        return match.group(1)


def provider(transport=None):
    return SendPK(mode(), transport=transport)


def enqueue_tracking(cur, seller_id, order_id):
    """Queue the tracking SMS for a shipped order if the seller switched it on."""
    cur.execute("select s.sms_tracking, c.no_sms from orders o join sellers s on s.id=o.seller_id "
                "join customers c on c.id=o.customer_id where o.id=%s and o.seller_id=%s", (order_id, seller_id))
    row = cur.fetchone()
    if not row or not row[0]:
        return False
    status, error = ("skipped", "customer asked for no SMS") if row[1] else ("queued", None)
    cur.execute("insert into sms_messages (seller_id,order_id,kind,provider,mode,status,error) "
                "values (%s,%s,'tracking','sendpk',%s,%s,%s) on conflict (order_id,kind) do nothing",
                (seller_id, order_id, mode(), status, error))
    return status == "queued"


def _variables(cur, order_id):
    import orders_service as osvc
    cur.execute("select s.name from orders o join sellers s on s.id=o.seller_id where o.id=%s", (order_id,))
    shop = cur.fetchone()[0]
    return {"shop": shop[:30], "link": osvc.track_url(order_id)}


def send_due(conn, limit=20, transport=None, now=None) -> int:
    """Send queued tracking SMS during allowed hours. Returns how many were sent."""
    if not within_hours(now):
        return 0
    import orders_service as osvc
    cur = conn.cursor()
    sent = 0
    try:
        cur.execute("select id,order_id from sms_messages where status='queued' and attempts < %s "
                    "order by created_at limit %s", (MAX_ATTEMPTS, limit))
        rows = cur.fetchall()
        conn.commit()
        sender = None
        for sms_id, order_id in rows:
            cur.execute("select c.no_sms from orders o join customers c on c.id=o.customer_id where o.id=%s",
                        (order_id,))
            if cur.fetchone()[0]:
                cur.execute("update sms_messages set status='skipped', error='customer asked for no SMS' "
                            "where id=%s", (sms_id,))
                conn.commit()
                continue
            try:
                sender = sender or provider(transport)
                ref = sender.send(osvc.customer_phone(cur, order_id) or "", _variables(cur, order_id))
                cur.execute("update sms_messages set status='sent', provider_ref=%s, sent_at=now(), "
                            "attempts=attempts+1, error=null where id=%s", (ref, sms_id))
                sent += 1
            except SmsError as exc:
                cur.execute("update sms_messages set attempts=attempts+1, error=%s, "
                            "status=case when attempts+1 >= %s then 'failed' else 'queued' end where id=%s",
                            (str(exc)[:200], MAX_ATTEMPTS, sms_id))
            conn.commit()
        return sent
    finally:
        cur.close()
