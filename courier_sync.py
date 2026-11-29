"""Courier tracking: polling, webhook nudges, and turning final statuses into outcomes.

- Every dispatched parcel with an API courier and a tracking number gets a
  next_poll_at. The worker calls poll_due() about once a minute.
- A courier status that maps to delivered / returned / refused becomes a normal
  DeliveryOutcome event (source "courier"); its idempotency key is the same one the
  seller's own Delivered/Returned tap uses, so an order gets one outcome, whoever
  reports it first. Only set_status() changes the order.
- Failures back off (15 min, 30 min, 1 h ... up to 12 h) and stop after 12 tries; the
  seller can still mark the outcome by hand.
- Webhooks (Leopards and any courier that pushes): the payload is not trusted. It is
  only a reason to re-check the parcels it mentions through the courier's tracking API.
"""
import hashlib
import os

import couriers
import events as ev

MAX_FAILURES = 12


def first_poll_minutes() -> int:
    return int(os.getenv("COURIER_FIRST_POLL_MINUTES") or "60")


def poll_minutes() -> int:
    return int(os.getenv("COURIER_POLL_MINUTES") or "180")


def backoff_minutes(failures: int) -> int:
    return min(15 * 2 ** max(0, failures - 1), 720)


def has_account(cur, seller_id, code) -> bool:
    cur.execute("select 1 from seller_integrations where seller_id=%s and kind='courier' and provider=%s",
                (seller_id, code))
    return cur.fetchone() is not None


def refresh(cur, seller_id, order_id, source="poll", transport=None) -> dict:
    """Ask the courier about one parcel now. Raises couriers.CourierError on failure
    (after recording it), so a seller's 'Refresh' tap can show the reason."""
    from worker import handle_now
    cur.execute(
        "select d.courier_code,d.tracking_no,d.courier_status,o.status,d.poll_failures from deliveries d "
        "join orders o on o.id=d.order_id where d.order_id=%s and o.seller_id=%s for update of d",
        (order_id, seller_id))
    row = cur.fetchone()
    if not row or not row[0] or not row[1]:
        raise couriers.CourierError("This parcel has no courier tracking.")
    code, tracking_no, last_status, order_status, failures = row
    if order_status != "dispatched":
        return {"status": order_status, "courier_status": last_status, "changed": False}
    try:
        result = couriers.api_adapter(cur, seller_id, code, transport=transport).track(tracking_no)
    except couriers.CourierError as exc:
        failures += 1
        cur.execute(
            "update deliveries set poll_failures=%s, last_poll_error=%s, next_poll_at=case when %s "
            "then now() + make_interval(mins => %s) end where order_id=%s",
            (failures, str(exc)[:200], failures < MAX_FAILURES, backoff_minutes(failures), order_id))
        cur.execute("update seller_integrations set last_error=%s, updated_at=now() "
                    "where seller_id=%s and kind='courier' and provider=%s", (str(exc)[:200], seller_id, code))
        raise
    changed = result.raw_status != (last_status or "")
    if changed and result.raw_status:
        cur.execute("insert into courier_events (order_id,courier,raw_status,mapped,source) values (%s,%s,%s,%s,%s)",
                    (order_id, code, result.raw_status[:200], result.mapped, source))
    cur.execute(
        "update deliveries set courier_status=%s, courier_status_at=now(), poll_failures=0, last_poll_error=null, "
        "next_poll_at=case when %s then null else now() + make_interval(mins => %s) end, updated_at=now() "
        "where order_id=%s", (result.raw_status[:200] or None, bool(result.mapped), poll_minutes(), order_id))
    cur.execute("update seller_integrations set last_ok_at=now(), last_error=null "
                "where seller_id=%s and kind='courier' and provider=%s", (seller_id, code))
    if result.mapped:
        handle_now(cur, ev.DeliveryOutcome(
            seller_id=seller_id, correlation_id=order_id, order_id=order_id, outcome=result.mapped,
            reason=f"{couriers.NAMES.get(code, code)}: {result.raw_status}"[:200], source="courier",
            idempotency_key=f"do-{order_id}"))
    cur.execute("select status from orders where id=%s", (order_id,))
    return {"status": cur.fetchone()[0], "courier_status": result.raw_status, "mapped": result.mapped,
            "changed": changed}


def poll_due(conn, limit=20, transport=None) -> int:
    """Check parcels whose next_poll_at has passed. Returns how many were tried."""
    cur = conn.cursor()
    try:
        cur.execute(
            "select d.order_id, o.seller_id from deliveries d join orders o on o.id=d.order_id "
            "where d.next_poll_at <= now() and o.status='dispatched' and d.courier_code is not null "
            "and d.tracking_no is not null order by d.next_poll_at limit %s", (limit,))
        due = cur.fetchall()
        conn.commit()
        for order_id, seller_id in due:
            try:
                refresh(cur, seller_id, order_id, "poll", transport=transport)
                conn.commit()
            except couriers.CourierError as exc:
                conn.commit()          # keep the recorded failure and the next try time
                print(f"   courier poll {str(order_id)[:8]}: {str(exc)[:80]}")
            except Exception as exc:
                conn.rollback()
                cur.execute("update deliveries set poll_failures=poll_failures+1, last_poll_error=%s, "
                            "next_poll_at=now() + interval '1 hour' where order_id=%s",
                            (type(exc).__name__, order_id))
                conn.commit()
                print(f"   courier poll {str(order_id)[:8]} failed ({type(exc).__name__})")
        return len(due)
    finally:
        cur.close()


def hook_lookup(cur, provider, token):
    """The seller whose courier webhook address this is, or None."""
    if not token or len(token) > 64:
        return None
    cur.execute("select seller_id from seller_integrations where kind='courier' and provider=%s "
                "and hook_token_hash=%s", (provider, hashlib.sha256(token.encode()).hexdigest()))
    row = cur.fetchone()
    return row[0] if row else None


def _strings(value, out, depth=0):
    if depth > 6 or len(out) > 500:
        return
    if isinstance(value, dict):
        for v in value.values():
            _strings(v, out, depth + 1)
    elif isinstance(value, list):
        for v in value:
            _strings(v, out, depth + 1)
    elif isinstance(value, (str, int)) and not isinstance(value, bool):
        for part in str(value).replace(";", ",").split(","):
            part = part.strip()
            if 3 <= len(part) <= 40:
                out.add(part)


def nudge(cur, seller_id, provider, payload, transport=None) -> int:
    """A courier pushed something: re-check the seller's dispatched parcels it mentions."""
    mentioned = set()
    _strings(payload, mentioned)
    if not mentioned:
        return 0
    cur.execute(
        "select d.order_id from deliveries d join orders o on o.id=d.order_id where o.seller_id=%s "
        "and o.status='dispatched' and d.courier_code=%s and d.tracking_no = any(%s) limit 50",
        (seller_id, provider, list(mentioned)))
    checked = 0
    for (order_id,) in cur.fetchall():
        try:
            refresh(cur, seller_id, order_id, "webhook", transport=transport)
            checked += 1
        except couriers.CourierError:
            pass
    return checked
