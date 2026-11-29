"""Admin view for us (/api/admin/*): every seller's usage, bill, link rates and
AI cost. No customer names, phones or addresses are returned."""
import os
import secrets

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field

import billing
from config import admin_token
from deps import client_ip, get_db

router = APIRouter(prefix="/api/admin")


def require_admin(x_admin_token: str | None = Header(default=None)):
    expected = admin_token()
    if not expected:
        raise HTTPException(status_code=503, detail="admin_not_configured")
    if not x_admin_token or not secrets.compare_digest(x_admin_token, expected):
        raise HTTPException(status_code=401, detail="admin_sign_in_required")


def _usd(tokens_in, tokens_out):
    try:
        rate_in = float(os.getenv("GEMINI_INPUT_USD_PER_MILLION", ""))
        rate_out = float(os.getenv("GEMINI_OUTPUT_USD_PER_MILLION", ""))
    except ValueError:
        return None
    return round(((tokens_in or 0) * rate_in + (tokens_out or 0) * rate_out) / 1_000_000, 4)


@router.get("/overview", dependencies=[Depends(require_admin)])
def overview(conn=Depends(get_db)):
    cur = conn.cursor()
    try:
        tz = billing.TZ
        cur.execute("""
            select s.id, s.name, s.slug, s.created_at, s.first_order_at, s.last_seen_at,
              s.confirm_method, s.courier,
              (select count(*) from products p where p.seller_id=s.id and p.active),
              (select count(*) from orders o where o.seller_id=s.id),
              (select count(*) from billing_events b where b.seller_id=s.id and
                 date_trunc('month', timezone(%s, b.created_at)) = date_trunc('month', timezone(%s, now()))),
              (select count(*) from orders o where o.seller_id=s.id and o.status in ('refused','returned')),
              (select count(*) from orders o where o.seller_id=s.id and o.status='delivered'),
              (select count(*) filter (where cs.sent_at is not null) from call_sessions cs
                 join orders o on o.id=cs.order_id where o.seller_id=s.id and cs.provider='link'),
              (select count(*) filter (where cs.opened_at is not null) from call_sessions cs
                 join orders o on o.id=cs.order_id where o.seller_id=s.id and cs.provider='link'),
              (select count(*) from confirmation_calls cc join orders o on o.id=cc.order_id
                 where o.seller_id=s.id),
              (select coalesce(sum(tokens_in),0) from agent_runs a where a.seller_id=s.id
                 or a.order_id in (select id from orders where seller_id=s.id)),
              (select coalesce(sum(tokens_out),0) from agent_runs a where a.seller_id=s.id
                 or a.order_id in (select id from orders where seller_id=s.id)),
              (select count(*) from billing_events b where b.seller_id=s.id)
            from sellers s order by s.created_at desc limit 500""", (tz, tz))
        sellers = []
        for r in cur.fetchall():
            ai_cost = _usd(r[16], r[17])
            shipped_all = r[18]
            sellers.append({
                "shop": r[1], "slug": r[2], "created_at": r[3].isoformat(),
                "minutes_to_first_order": round((r[4] - r[3]).total_seconds() / 60, 1) if r[4] else None,
                "last_seen_at": r[5].isoformat() if r[5] else None,
                "confirm_method": r[6], "courier": r[7], "products": r[8], "orders": r[9],
                "shipped_this_month": r[10], "bill_this_month_rs": billing.bill_for(r[10]),
                "returned": r[11], "delivered": r[12],
                "links_sent": r[13], "links_opened": r[14], "confirmations_answered": r[15],
                "ai_tokens_in": r[16], "ai_tokens_out": r[17], "ai_cost_usd": ai_cost,
                "ai_cost_usd_per_shipped": round(ai_cost / shipped_all, 4) if ai_cost and shipped_all else None,
            })
        cur.execute("select coalesce(sum(tokens_in),0), coalesce(sum(tokens_out),0), count(*) from agent_runs")
        tin, tout, runs = cur.fetchone()
        cur.execute("select type, last_error, created_at from events where failed_at is not null "
                    "order by created_at desc limit 20")
        failed = [{"type": t, "error": e, "at": c.isoformat()} for t, e, c in cur.fetchall()]
        cur.execute("select count(*) from events where processed_at is null")
        queued = cur.fetchone()[0]
        active_7d = sum(1 for s in sellers if s["last_seen_at"] and s["last_seen_at"] >= _days_ago(7))
        import prepaid
        cur.execute("select provider, mode, count(*) from seller_integrations group by 1,2 order by 1,2")
        integrations = [{"provider": p, "mode": m, "accounts": n} for p, m, n in cur.fetchall()]
        cur.execute("select count(*) filter (where next_poll_at is not null), count(*) filter (where poll_failures > 0), "
                    "count(*) filter (where courier_code is not null and next_poll_at is null and last_poll_error is not null) "
                    "from deliveries")
        polling, poll_failing, poll_stopped = cur.fetchone()
        cur.execute("select status, count(*) from sms_messages group by 1")
        sms_counts = dict(cur.fetchall())
        cur.execute("select count(*) from bill_payments where status='submitted'")
        bills_to_review = cur.fetchone()[0]
        return {
            "totals": {
                "sellers": len(sellers), "active_7d": active_7d,
                "with_first_order": sum(1 for s in sellers if s["minutes_to_first_order"] is not None),
                "orders": sum(s["orders"] for s in sellers),
                "shipped_this_month": sum(s["shipped_this_month"] for s in sellers),
                "bill_this_month_rs": sum(s["bill_this_month_rs"] for s in sellers),
                "links_sent": sum(s["links_sent"] for s in sellers),
                "links_opened": sum(s["links_opened"] for s in sellers),
                "ai_runs": runs, "ai_cost_usd": _usd(tin, tout),
                "events_queued": queued,
            },
            "ai_cost_configured": _usd(0, 0) is not None,
            "sellers": sellers, "failed_events": failed,
            "integrations": integrations, "prepaid": prepaid.stats(cur),
            "courier_polling": {"waiting": polling, "failing": poll_failing, "stopped": poll_stopped},
            "sms": sms_counts, "bills_to_review": bills_to_review,
        }
    finally:
        cur.close()


def _days_ago(days):
    from datetime import datetime, timedelta, timezone
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()


# Proxy headers worth knowing about when choosing TRUSTED_PROXY_HOPS.
_PROXY_HEADERS = ("x-forwarded-for", "x-forwarded-proto", "x-forwarded-host", "x-real-ip",
                  "true-client-ip", "cf-connecting-ip", "forwarded", "cf-ray")


@router.get("/request-check", dependencies=[Depends(require_admin)])
def request_check(request: Request, probe: str = ""):
    """How forwarding headers reach the app behind the host's proxy (docs/RUNBOOK.md).
    Send a made-up address as both `probe` and X-Forwarded-For: the answer says where
    it landed and whether the rate limiter would have believed it. Returns positions
    and header names only, never an address."""
    entries = [e.strip() for e in request.headers.get("x-forwarded-for", "").split(",") if e.strip()]
    return {
        "forwarded_for_entries": len(entries),
        "probe_position": entries.index(probe) if probe and probe in entries else None,
        "rate_limit_uses_probe": bool(probe) and client_ip(request) == probe,
        "trusted_proxy_hops": os.getenv("TRUSTED_PROXY_HOPS") or "1",
        "proxy_headers_present": [h for h in _PROXY_HEADERS if h in request.headers],
        "scheme_seen": request.url.scheme,
    }


# ---------- bill payments (manual screenshots need a person to check them) ----------
@router.get("/payments", dependencies=[Depends(require_admin)])
def payments_list(conn=Depends(get_db)):
    cur = conn.cursor()
    try:
        cur.execute("select b.id,s.name,b.month,b.amount_rs,b.method,b.mode,b.status,b.reference,b.proof_id,"
                    "b.review_note,b.created_at from bill_payments b join sellers s on s.id=b.seller_id "
                    "order by (b.status='submitted') desc, b.created_at desc limit 200")
        return {"payments": [{"id": str(r[0]), "shop": r[1], "month": r[2], "amount_rs": r[3], "method": r[4],
                              "mode": r[5], "status": r[6], "reference": r[7], "has_proof": r[8] is not None,
                              "note": r[9], "created_at": r[10].isoformat()} for r in cur.fetchall()]}
    finally:
        cur.close()


@router.get("/payments/{payment_id}/proof", dependencies=[Depends(require_admin)])
def payment_proof(payment_id: UUID, conn=Depends(get_db)):
    cur = conn.cursor()
    try:
        cur.execute("select pr.content_type, pr.data from bill_payments b join payment_proofs pr on pr.id=b.proof_id "
                    "where b.id=%s", (payment_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="not_found")
        return Response(bytes(row[1]), media_type=row[0], headers={"Cache-Control": "private, no-store"})
    finally:
        cur.close()


class ReviewIn(BaseModel):
    decision: Literal["approve", "reject"]
    note: str = Field(default="", max_length=200)


@router.post("/payments/{payment_id}", dependencies=[Depends(require_admin)])
def payment_review(payment_id: UUID, payload: ReviewIn, conn=Depends(get_db)):
    import billpay
    cur = conn.cursor()
    try:
        try:
            status = billpay.review(cur, payment_id, payload.decision, payload.note)
        except billpay.BillError as exc:
            raise HTTPException(status_code=409 if exc.code != "not_found" else 404, detail=exc.code)
        conn.commit()
        return {"ok": True, "status": status}
    finally:
        cur.close()
