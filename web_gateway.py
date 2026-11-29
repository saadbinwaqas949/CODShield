"""CODShield web server: pages, customer chat, seller app API, call webhooks.
Event handlers run in worker.py (started alongside by run.py)."""
from collections import defaultdict, deque
import hashlib
import json
import os
import re
import secrets
import time
from decimal import Decimal
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import Iterator
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from db import connect, save_event
import events as ev
from gateway import receive_message, start_conversation
from call_agent import finish_call, next_turn, opening, order_context
from call_providers.twilio import valid_signature, twiml_say
from psycopg2.extras import Json


import admin_api
import integrations_api
import pay_api
import public_api
import seller_api

app = FastAPI(title="CODShield", docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(seller_api.router)
app.include_router(integrations_api.router)
app.include_router(public_api.router)
app.include_router(pay_api.router)
app.include_router(admin_api.router)


class _FreshStatic(StaticFiles):
    """Browsers re-check scripts and styles on every load (a cheap 304 when nothing
    changed), so a page never runs with an older cached i18n.js or app.js after an update."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


app.mount("/static", _FreshStatic(directory=Path(__file__).parent / "web" / "static"), name="static")
CALL_PAGE = Path(__file__).parent / "web" / "call.html"
RATE_WINDOW_SECONDS = 60
RATE_LIMIT = 10
PRODUCT_IMAGES_DIR = Path(__file__).parent / "uploads" / "products"
MAX_PRODUCT_IMAGE_BYTES = 5 * 1024 * 1024
_send_times: dict[str, deque[float]] = defaultdict(deque)
_rate_lock = Lock()


class StartRequest(BaseModel):
    phone: str = Field(min_length=1, max_length=64)
    name: str | None = Field(default=None, max_length=200)
    shop: str | None = Field(default=None, max_length=40)


class SendRequest(BaseModel):
    conversation_id: UUID
    text: str = Field(min_length=1, max_length=500)


def get_db() -> Iterator:
    """Use one database connection per API request."""
    conn = connect()
    try:
        yield conn
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# Load a conversation and its seller from the database.
def _conversation(cur, conversation_id: UUID):
    cur.execute(
        "select c.seller_id,cu.phone_hash from conversations c "
        "join customers cu on cu.id=c.customer_id where c.id=%s",
        (conversation_id,),
    )
    return cur.fetchone()


# Apply the per-conversation message rate limit.
def _allow_send(conversation_id: UUID) -> bool:
    now = monotonic()
    key = str(conversation_id)
    with _rate_lock:
        times = _send_times[key]
        while times and now - times[0] >= RATE_WINDOW_SECONDS:
            times.popleft()
        if len(times) >= RATE_LIMIT:
            return False
        times.append(now)
        # Keep abandoned demo conversations from growing this process-local map forever.
        if len(_send_times) > 5000:
            for old_key in list(_send_times):
                old_times = _send_times[old_key]
                while old_times and now - old_times[0] >= RATE_WINDOW_SECONDS:
                    old_times.popleft()
                if not old_times:
                    _send_times.pop(old_key, None)
        return True


WEB = Path(__file__).parent / "web"


def _page(name):
    return FileResponse(WEB / name, media_type="text/html; charset=utf-8",
                        headers={"Cache-Control": "no-cache"})


@app.get("/")
def landing():
    return _page("landing.html")


@app.get("/app")
def seller_app():
    return _page("app.html")


@app.get("/admin")
def admin_page():
    return _page("admin.html")


@app.get("/s/{slug}")
def shop_page(slug: str):
    return _page("shop.html")


@app.get("/s/{slug}/chat")
def chat_page(slug: str):
    return _page("chat.html")


@app.get("/c/{token}")
def confirm_page(token: str):
    return _page("confirm.html")


@app.get("/t/{token}")
def track_page(token: str):
    return _page("track.html")


@app.get("/paid")
def paid_page():
    return _page("paid.html")


@app.get("/healthz")
def healthz():
    """Liveness plus a database round trip; never returns configuration values.
    db_ms is one query's round trip: every page pays it per query, so it shows
    whether the app and the database run in the same region."""
    try:
        conn = connect()
        try:
            cur = conn.cursor()
            started = time.perf_counter()
            cur.execute("select 1")
            cur.fetchone()
            db_ms = round((time.perf_counter() - started) * 1000, 1)
            cur.close()
        finally:
            conn.close()
        return {"ok": True, "database": "ok", "db_ms": db_ms}
    except Exception as exc:
        return JSONResponse({"ok": False, "database": type(exc).__name__}, status_code=503)


# Create a customer conversation and return its identifier.
@app.post("/api/chat/start")
def start_chat(payload: StartRequest, conn=Depends(get_db)):
    phone = payload.phone.strip()
    if not phone:
        raise HTTPException(status_code=422, detail="Phone number is required")
    cur = conn.cursor()
    try:
        try:
            _seller_id, conversation_id, _phone_hash = start_conversation(
                cur, phone, name=payload.name.strip() if payload.name else None, slug=payload.shop,
            )
        except (TypeError, LookupError):
            raise HTTPException(status_code=404, detail="Shop not found")
        except ValueError:
            raise HTTPException(status_code=422, detail="Phone number must be a Pakistani mobile number")
        conn.commit()
        return {"conversation_id": str(conversation_id)}
    finally:
        cur.close()


# Save a customer message and enqueue its event.
@app.post("/api/chat/send")
def send_chat(payload: SendRequest, conn=Depends(get_db)):
    text = payload.text.strip()
    if not text:
        raise HTTPException(status_code=422, detail="Message cannot be empty")
    cur = conn.cursor()
    try:
        conversation = _conversation(cur, payload.conversation_id)
        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")
        if not _allow_send(payload.conversation_id):
            raise HTTPException(status_code=429, detail="Please wait before sending another message")
        seller_id, phone_hash = conversation
        receive_message(cur, seller_id, payload.conversation_id, phone_hash, text)
        conn.commit()
        return {"ok": True}
    finally:
        cur.close()


# Return conversation messages and optional order details.
@app.get("/api/chat/messages")
def chat_messages(
    conversation_id: UUID,
    after: UUID | None = None,
    debug: bool = Query(default=False),
    conn=Depends(get_db),
):
    cur = conn.cursor()
    try:
        if not _conversation(cur, conversation_id):
            raise HTTPException(status_code=404, detail="Conversation not found")

        if after is None:
            cur.execute(
                "select id,direction,body,created_at from messages "
                "where conversation_id=%s order by created_at,id",
                (conversation_id,),
            )
        else:
            cur.execute(
                "select created_at from messages where id=%s and conversation_id=%s",
                (after, conversation_id),
            )
            cursor_row = cur.fetchone()
            if not cursor_row:
                return {"messages": [], "order": _latest_order(cur, conversation_id, debug)}
            cur.execute(
                "select id,direction,body,created_at from messages where conversation_id=%s "
                "and (created_at>%s or (created_at=%s and id>%s)) order by created_at,id",
                (conversation_id, cursor_row[0], cursor_row[0], after),
            )
        messages = []
        for mid, direction, body, created_at in cur.fetchall():
            cur.execute("select media_urls from messages where id=%s and conversation_id=%s",
                        (mid, conversation_id))
            media_row = cur.fetchone()
            media_urls = media_row[0] if media_row else []
            messages.append({"id": str(mid), "direction": direction, "body": body or "",
                             "created_at": created_at.isoformat(), "media_urls": media_urls or []})
        cur.execute("select handoff_mode from conversations where id=%s", (conversation_id,))
        mode = cur.fetchone()
        return {"messages": messages, "order": _latest_order(cur, conversation_id, debug),
                "handoff_mode": mode[0] if mode else "ai"}
    finally:
        cur.close()


# Load the latest order summary for a conversation.
def _latest_order(cur, conversation_id: UUID, debug: bool):
    cur.execute(
        "select id,status,risk_level from orders where conversation_id=%s "
        "order by created_at desc limit 1",
        (conversation_id,),
    )
    row = cur.fetchone()
    if not row:
        return None
    order = {"status": row[1], "risk_level": row[2]}
    if debug and os.getenv("CHAT_DEBUG") == "1":
        cur.execute(
            "select reasons from risk_assessments where order_id=%s "
            "order by created_at desc limit 1",
            (row[0],),
        )
        reasons = cur.fetchone()
        order["risk_reasons"] = reasons[0] if reasons else []
    return order


# Allow only supported HTTPS or local product-image URLs.
def _valid_product_image_url(url: str) -> bool:
    return url.startswith("https://") or bool(re.fullmatch(
        r"/product-images/[a-f0-9]{32}\.(?:jpg|png|webp)", url
    ))


# Serve a validated product image from local storage.
@app.get("/product-images/{filename}")
def product_image(filename: str):
    if not re.fullmatch(r"[a-f0-9]{32}\.(?:jpg|png|webp)", filename):
        raise HTTPException(status_code=404, detail="Product image not found")
    path = PRODUCT_IMAGES_DIR / filename
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Product image not found")
    return FileResponse(path)


# Load a browser-call session using its private token.
def _browser_session(cur, token, lock=False):
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    cur.execute(
        "select cs.id,cs.order_id,cs.attempt,cs.status,cs.transcript,o.seller_id "
        "from call_sessions cs join orders o on o.id=cs.order_id "
        "where cs.token_hash=%s and cs.provider='browser'" + (" for update" if lock else ""), (token_hash,),
    )
    row = cur.fetchone()
    if not row:
        return None
    data = row[4] if isinstance(row[4], dict) else json.loads(row[4] or "{}")
    return {"id": row[0], "order_id": row[1], "attempt": row[2], "status": row[3],
            "seller_id": row[5], **data}


# Serve the active browser confirmation-call page.
@app.get("/call/{token}")
def browser_call(token: str, conn=Depends(get_db)):
    if len(token) > 128:
        raise HTTPException(status_code=404, detail="Call link not found")
    cur = conn.cursor()
    try:
        session = _browser_session(cur, token)
        if not session or session["status"] != "active":
            raise HTTPException(status_code=404, detail="Call link is no longer active")
        return FileResponse(CALL_PAGE, media_type="text/html; charset=utf-8")
    finally:
        cur.close()


# Load the opening prompt for an active browser call.
@app.get("/api/calls/browser/{token}")
def browser_call_info(token: str, conn=Depends(get_db)):
    cur = conn.cursor()
    try:
        session = _browser_session(cur, token)
        if not session or session["status"] != "active":
            raise HTTPException(status_code=404, detail="Call link is no longer active")
        context = session.get("context", {})
        return {"say": opening(context), "items": context.get("items", []),
                "total": context.get("total"), "address": context.get("address")}
    finally:
        cur.close()


# Process a customer response in a browser call.
@app.post("/api/calls/browser/{token}/turn")
def browser_call_turn(token: str, payload: dict, conn=Depends(get_db)):
    text = payload.get("text")
    if text is not None and (not isinstance(text, str) or len(text) > 500):
        raise HTTPException(status_code=422, detail="Turn must be at most 500 characters")
    cur = conn.cursor()
    try:
        session = _browser_session(cur, token, lock=True)
        if not session or session["status"] != "active":
            raise HTTPException(status_code=404, detail="Call session is not active")
        result = next_turn(session, text)
        cur.execute("update call_sessions set transcript=%s where id=%s",
                    (Json({k: session[k] for k in ("context", "transcript", "turns", "silence_count", "recognition_failures")}), session["id"]))
        if result["done"]:
            finish_call(cur, session, result["outcome"], result.get("new_address"))
        conn.commit()
        return {"say": result["say"], "done": result["done"]}
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()


# Load a Twilio session and verify its related seller.
def _twilio_session(cur, session_id, lock=False):
    cur.execute(
        "select cs.id,cs.order_id,cs.attempt,cs.status,cs.transcript,o.seller_id "
        "from call_sessions cs join orders o on o.id=cs.order_id "
        "where cs.id=%s and cs.provider='twilio'" + (" for update" if lock else ""), (session_id,),
    )
    row = cur.fetchone()
    if not row:
        return None
    data = row[4] if isinstance(row[4], dict) else json.loads(row[4] or "{}")
    return {"id": row[0], "order_id": row[1], "attempt": row[2], "status": row[3],
            "seller_id": row[5], **data}


# Parse the form fields sent by Twilio.
async def _twilio_form(request: Request):
    raw = (await request.body()).decode("utf-8", "replace")
    from urllib.parse import parse_qs
    return {key: values[-1] for key, values in parse_qs(raw, keep_blank_values=True).items()}


# Verify that a Twilio webhook request is authentic.
def _twilio_signature_ok(request: Request, form):
    base = os.getenv("PUBLIC_BASE_URL", "").rstrip("/")
    if not base:
        return False
    url = base + request.url.path + ("?" + request.url.query if request.url.query else "")
    return valid_signature(url, form, request.headers.get("X-Twilio-Signature"), os.getenv("TWILIO_AUTH_TOKEN", ""))


# Return the opening TwiML for a valid call session.
@app.post("/api/calls/twilio/{session_id}")
async def twilio_call_start(session_id: UUID, request: Request, conn=Depends(get_db)):
    form = await _twilio_form(request)
    if not _twilio_signature_ok(request, form):
        raise HTTPException(status_code=403, detail="Invalid Twilio signature")
    cur = conn.cursor()
    try:
        session = _twilio_session(cur, session_id)
        if not session or session["status"] != "active":
            raise HTTPException(status_code=404, detail="Call session not found")
        url = os.getenv("PUBLIC_BASE_URL", "").rstrip("/") + f"/api/calls/twilio/{session_id}/turn"
        xml = twiml_say(opening(session.get("context", {})), url, language="en-IN",
                        trial=os.getenv("TWILIO_TRIAL", "false").lower() == "true")
        return Response(xml, media_type="application/xml")
    finally:
        cur.close()


# Process a signed Twilio speech or keypad response.
@app.post("/api/calls/twilio/{session_id}/turn")
async def twilio_call_turn(session_id: UUID, request: Request, conn=Depends(get_db)):
    form = await _twilio_form(request)
    if not _twilio_signature_ok(request, form):
        raise HTTPException(status_code=403, detail="Invalid Twilio signature")
    cur = conn.cursor()
    try:
        session = _twilio_session(cur, session_id, lock=True)
        if not session or session["status"] != "active":
            return Response("<?xml version=\"1.0\"?><Response><Hangup/></Response>", media_type="application/xml")
        text = form.get("Digits") or form.get("SpeechResult") or None
        if text in ("1", "2"):
            text = "confirm" if text == "1" else "cancel"
        result = next_turn(session, text)
        cur.execute("update call_sessions set transcript=%s where id=%s",
                    (Json({k: session[k] for k in ("context", "transcript", "turns", "silence_count", "recognition_failures")}), session_id))
        if result["done"]:
            finish_call(cur, session, result["outcome"], result.get("new_address"))
            conn.commit()
            xml = "<?xml version=\"1.0\"?><Response><Say language=\"en-IN\">Thank you. Goodbye.</Say><Hangup/></Response>"
        else:
            conn.commit()
            action = os.getenv("PUBLIC_BASE_URL", "").rstrip("/") + f"/api/calls/twilio/{session_id}/turn"
            xml = twiml_say(result["say"], action, language="en-IN")
        return Response(xml, media_type="application/xml")
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
