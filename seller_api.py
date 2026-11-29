"""Seller app API (/api/seller/*). Every query is scoped to the signed-in seller."""
import json
import re
import secrets
import unicodedata
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4

import psycopg2
from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Request, Response
from psycopg2.extras import Json
from pydantic import BaseModel, Field

import auth
import billing
import events as ev
import importers
import llm
import orders_service as osvc
from config import ai_enabled, public_base_url
from deps import client_ip, get_db, rate_limit
from gateway import hash_phone
from phone_crypto import encrypt_phone, normalize_phone_pk
from worker import handle_now

router = APIRouter(prefix="/api/seller")

TODO = ("created", "scoring", "awaiting_confirmation", "needs_human", "cleared", "confirmed")
DONE = ("delivered", "refused", "returned", "cancelled")
VIEWS = {"todo": TODO, "shipped": ("dispatched",), "done": DONE}
MAX_UPLOAD_BYTES = 8 * 1024 * 1024
IMAGE_TYPES = {"image/jpeg": b"\xff\xd8\xff", "image/png": b"\x89PNG\r\n\x1a\n", "image/webp": b"RIFF"}
AUDIO_TYPES = {"audio/ogg", "audio/mpeg", "audio/mp3", "audio/wav", "audio/x-wav", "audio/webm",
               "audio/aac", "audio/mp4", "audio/x-m4a", "audio/flac", "audio/opus"}


def _err(http_status, code, **detail):
    raise HTTPException(status_code=http_status, detail={"code": code, **detail} if detail else code)


# ---------- sign-up and sign-in ----------
class SignupIn(BaseModel):
    shop_name: str = Field(min_length=2, max_length=80)
    phone: str = Field(min_length=10, max_length=20)
    pin: str = Field(min_length=4, max_length=8)
    language: Literal["ur", "roman", "en"] = "roman"


class LoginIn(BaseModel):
    phone: str = Field(min_length=10, max_length=20)
    pin: str = Field(min_length=4, max_length=8)


def _slug_base(name):
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")[:30].strip("-")
    return slug or "shop"


def _unique_slug(cur, name):
    base = _slug_base(name)
    candidates = [base] if base != "shop" else []
    candidates += [f"{base}-{secrets.token_hex(2)}" for _ in range(5)]
    for slug in candidates:
        cur.execute("select 1 from sellers where slug=%s", (slug,))
        if not cur.fetchone():
            return slug
    return f"{base}-{secrets.token_hex(4)}"


@router.post("/signup")
def signup(payload: SignupIn, request: Request, response: Response, conn=Depends(get_db)):
    rate_limit(f"signup:{client_ip(request)}", 10, 3600)
    if not auth.valid_pin(payload.pin):
        _err(422, "pin_invalid")
    try:
        phone = normalize_phone_pk(payload.phone)
    except ValueError:
        _err(422, "phone_invalid")
    shop_name = " ".join(payload.shop_name.split())
    cur = conn.cursor()
    try:
        phone_hash = hash_phone(phone)
        cur.execute("select 1 from sellers where phone_hash=%s", (phone_hash,))
        if cur.fetchone():
            _err(409, "phone_taken")
        seller_id = uuid4()
        cur.execute(
            "insert into sellers (id,name,slug,phone_hash,phone_enc,pin_hash,language,last_seen_at) "
            "values (%s,%s,%s,%s,%s,%s,%s,now())",
            (seller_id, shop_name, _unique_slug(cur, shop_name), phone_hash,
             psycopg2.Binary(encrypt_phone(phone)), auth.hash_pin(payload.pin), payload.language))
        token = auth.create_session(cur, seller_id)
        conn.commit()
    finally:
        cur.close()
    auth.set_cookie(response, token, request)
    return {"ok": True}


@router.post("/login")
def login(payload: LoginIn, request: Request, response: Response, conn=Depends(get_db)):
    rate_limit(f"login:{client_ip(request)}", 20, 600)
    try:
        phone = normalize_phone_pk(payload.phone)
    except ValueError:
        _err(401, "wrong_login")
    cur = conn.cursor()
    try:
        cur.execute("select id,pin_hash,locked_until from sellers where phone_hash=%s",
                    (hash_phone(phone),))
        row = cur.fetchone()
        if not row:
            auth.check_pin(payload.pin, None)
            _err(401, "wrong_login")
        seller_id, pin_hash, locked_until = row
        if not auth.login_allowed(locked_until):
            _err(423, "locked", minutes=auth.LOCK_MINUTES)
        if not auth.check_pin(payload.pin, pin_hash):
            auth.record_failed_login(cur, seller_id)
            conn.commit()
            _err(401, "wrong_login")
        auth.record_good_login(cur, seller_id)
        token = auth.create_session(cur, seller_id)
        conn.commit()
    finally:
        cur.close()
    auth.set_cookie(response, token, request)
    return {"ok": True}


@router.post("/logout")
def logout(response: Response, cs_session: str | None = Cookie(default=None), conn=Depends(get_db)):
    if cs_session:
        cur = conn.cursor()
        auth.end_session(cur, cs_session)
        conn.commit()
        cur.close()
    response.delete_cookie(auth.SESSION_COOKIE, path="/")
    return {"ok": True}


# ---------- profile and settings ----------
def _links(slug):
    base = public_base_url()
    return {"shop": f"{base}/s/{slug}", "chat": f"{base}/s/{slug}/chat"}


@router.get("/me")
def me(seller_id=auth.SellerId, conn=Depends(get_db)):
    cur = conn.cursor()
    try:
        cur.execute(
            "select name,slug,language,confirm_method,courier,baseline_return_pct,return_cost_rs,"
            "created_at,first_order_at from sellers where id=%s", (seller_id,))
        name, slug, language, confirm_method, courier, baseline, return_cost, created, first = cur.fetchone()
        cur.execute("select count(*) from products where seller_id=%s and active", (seller_id,))
        products = cur.fetchone()[0]
        cur.execute("select count(*), count(*) filter (where timezone(%s, created_at)::date = "
                    "timezone(%s, now())::date) from orders where seller_id=%s",
                    (billing.TZ, billing.TZ, seller_id))
        orders, today = cur.fetchone()
        cur.execute("select count(*) from conversations where seller_id=%s and handoff_mode in ('pending','human')",
                    (seller_id,))
        inbox = cur.fetchone()[0]
        return {
            "shop_name": name, "slug": slug, "language": language,
            "confirm_method": confirm_method, "courier": courier,
            "baseline_return_pct": float(baseline) if baseline is not None else None,
            "return_cost_rs": return_cost, "links": _links(slug),
            "counts": {"products": products, "orders": orders, "today": today, "inbox": inbox},
            "created_at": created.isoformat(), "first_order_at": first.isoformat() if first else None,
            "usage": billing.month_usage(cur, seller_id), "plan": billing.plan(),
            "ai_enabled": ai_enabled(),
        }
    finally:
        cur.close()


class SettingsIn(BaseModel):
    shop_name: str | None = Field(default=None, min_length=2, max_length=80)
    language: Literal["ur", "roman", "en"] | None = None
    confirm_method: Literal["link", "call", "none"] | None = None
    # API couriers need the seller's saved account (Settings -> Courier account).
    courier: Literal["manual", "tcs", "leopards", "postex", "trax", "mnp"] | None = None
    baseline_return_pct: float | None = Field(default=None, ge=0, le=100)
    return_cost_rs: int | None = Field(default=None, ge=0, le=100000)


@router.put("/settings")
def update_settings(payload: SettingsIn, seller_id=auth.SellerId, conn=Depends(get_db)):
    values = payload.model_dump(exclude_unset=True)
    if "shop_name" in values and values["shop_name"]:
        values["name"] = " ".join(values.pop("shop_name").split())
    values.pop("shop_name", None)
    if not values:
        return {"ok": True}
    cur = conn.cursor()
    try:
        if values.get("courier") not in (None, "manual"):
            import couriers
            cls = couriers.adapter_class(values["courier"])
            cur.execute("select 1 from seller_integrations where seller_id=%s and kind='courier' and provider=%s",
                        (seller_id, values["courier"]))
            if not cur.fetchone():
                _err(409, "courier_account_missing")
            if not cls.CAN_BOOK:
                _err(409, "courier_cannot_book")
        columns = ", ".join(f"{k}=%s" for k in values)  # keys come from the model, not the client
        cur.execute(f"update sellers set {columns} where id=%s", (*values.values(), seller_id))
        conn.commit()
        return {"ok": True}
    finally:
        cur.close()


# ---------- products ----------
def _valid_image_url(url):
    return isinstance(url, str) and len(url) <= 2048 and (
        url.startswith("https://") or bool(re.fullmatch(r"/img/[a-f0-9]{32}", url)) or
        bool(re.fullmatch(r"/product-images/[a-f0-9]{32}\.(?:jpg|png|webp)", url)))


class ProductIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    name_ur: str | None = Field(default=None, max_length=200)
    price: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    stock: int = Field(default=10, ge=0, le=1_000_000)
    description: str = Field(default="", max_length=3000)
    image_urls: list[str] = Field(default_factory=list, max_length=8)


class ProductsIn(BaseModel):
    products: list[ProductIn] = Field(min_length=1, max_length=200)


class ProductPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    name_ur: str | None = Field(default=None, max_length=200)
    price: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    stock: int | None = Field(default=None, ge=0, le=1_000_000)
    description: str | None = Field(default=None, max_length=3000)
    image_urls: list[str] | None = Field(default=None, max_length=8)
    active: bool | None = None


def _product_json(row):
    return {"id": str(row[0]), "name": row[1], "name_ur": row[2], "price": str(row[3]),
            "stock": row[4], "description": row[5] or "", "image_urls": row[6] or [],
            "active": row[7]}


PRODUCT_COLUMNS = "id,name,name_ur,price,stock,description,image_urls,active"


@router.get("/products")
def list_products(seller_id=auth.SellerId, conn=Depends(get_db)):
    cur = conn.cursor()
    try:
        cur.execute(f"select {PRODUCT_COLUMNS} from products where seller_id=%s "
                    "order by active desc, name", (seller_id,))
        return {"products": [_product_json(r) for r in cur.fetchall()]}
    finally:
        cur.close()


@router.post("/products")
def add_products(payload: ProductsIn, seller_id=auth.SellerId, conn=Depends(get_db)):
    for p in payload.products:
        if any(not _valid_image_url(u) for u in p.image_urls):
            _err(422, "image_url_invalid")
    cur = conn.cursor()
    try:
        ids = []
        for p in payload.products:
            name = " ".join(p.name.split())
            name_ur = " ".join((p.name_ur or "").split()) or None
            cur.execute(
                "insert into products (seller_id,name,name_ur,price,stock,description,image_urls) "
                "values (%s,%s,%s,%s,%s,%s,%s) returning id",
                (seller_id, name, name_ur, p.price, p.stock, p.description.strip(), Json(p.image_urls)))
            ids.append(str(cur.fetchone()[0]))
        conn.commit()
        return {"ok": True, "ids": ids}
    finally:
        cur.close()


@router.put("/products/{product_id}")
def update_product(product_id: UUID, payload: ProductPatch, seller_id=auth.SellerId, conn=Depends(get_db)):
    values = payload.model_dump(exclude_unset=True)
    if values.get("image_urls") is not None and any(not _valid_image_url(u) for u in values["image_urls"]):
        _err(422, "image_url_invalid")
    if "name" in values and values["name"] is None:
        values.pop("name")
    if "image_urls" in values:
        values["image_urls"] = Json(values["image_urls"] or [])
    if not values:
        return {"ok": True}
    cur = conn.cursor()
    try:
        columns = ", ".join(f"{k}=%s" for k in values)  # keys come from the model, not the client
        cur.execute(f"update products set {columns} where id=%s and seller_id=%s",
                    (*values.values(), product_id, seller_id))
        if cur.rowcount == 0:
            _err(404, "not_found")
        conn.commit()
        return {"ok": True}
    finally:
        cur.close()


async def _read_body(request: Request, limit=MAX_UPLOAD_BYTES) -> bytes:
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > limit:
            _err(413, "file_too_large", max_mb=limit // (1024 * 1024))
    if not data:
        _err(422, "file_empty")
    return bytes(data)


@router.post("/products/images")
async def upload_image(request: Request, seller_id=auth.SellerId, conn=Depends(get_db)):
    mime = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if mime not in IMAGE_TYPES:
        _err(415, "image_type")
    data = await _read_body(request, 3 * 1024 * 1024)
    ok = data[8:12] == b"WEBP" if mime == "image/webp" else data.startswith(IMAGE_TYPES[mime])
    if not ok:
        _err(415, "image_type")
    cur = conn.cursor()
    try:
        cur.execute("insert into product_images (seller_id,content_type,data) values (%s,%s,%s) returning id",
                    (seller_id, mime, psycopg2.Binary(data)))
        image_id = cur.fetchone()[0]
        conn.commit()
        return {"url": f"/img/{image_id.hex}"}
    finally:
        cur.close()


class TextIn(BaseModel):
    text: str = Field(min_length=1, max_length=20000)


@router.post("/products/parse")
def parse_products(payload: TextIn, seller_id=auth.SellerId):
    return {"rows": importers.parse_product_text(payload.text), "used_ai": False}


@router.post("/products/parse-file")
async def parse_product_file(request: Request, seller_id=auth.SellerId, conn=Depends(get_db)):
    mime = request.headers.get("content-type", "").split(";")[0].strip().lower()
    data = await _read_body(request)
    if mime in ("text/csv", "text/plain", "application/vnd.ms-excel", "text/tab-separated-values"):
        return {"rows": importers.parse_product_csv_bytes(data), "used_ai": False}
    if mime not in IMAGE_TYPES and mime not in AUDIO_TYPES:
        _err(415, "file_type")
    if not ai_enabled():
        _err(503, "ai_off")
    rate_limit(f"ai-import:{seller_id}", 30, 3600)
    cur = conn.cursor()
    try:
        mime = {"audio/opus": "audio/ogg", "audio/x-wav": "audio/wav", "audio/mp3": "audio/mpeg",
                "audio/x-m4a": "audio/mp4"}.get(mime, mime)
        try:
            rows = importers.parse_product_media(data, mime, cur=cur, seller_id=seller_id)
        except llm.AIUnavailable:
            conn.commit()
            _err(502, "ai_failed")
        conn.commit()
        return {"rows": rows, "used_ai": True}
    finally:
        cur.close()


# ---------- orders ----------
ORDER_SELECT = """
select o.id,o.status,o.total_amount,o.risk_score,o.risk_level,o.created_at,o.updated_at,o.source,
       cu.name,a.raw_text,a.city,a.area,a.address_flags,
       (select coalesce(json_agg(json_build_object('name',p.name,'name_ur',p.name_ur,'qty',oi.qty,
               'unit_price',oi.unit_price) order by p.name),'[]'::json)
          from order_items oi join products p on p.id=oi.product_id where oi.order_id=o.id) items,
       (select reasons from risk_assessments where order_id=o.id order by created_at desc limit 1) reasons,
       cs.provider,cs.status,cs.sent_at,cs.opened_at,cs.id,
       (select outcome from confirmation_calls where order_id=o.id order by created_at desc limit 1) call_outcome,
       d.courier,d.tracking_no,d.mode,d.outcome,d.booked_at,
       d.courier_code,d.courier_status,d.courier_status_at,d.last_poll_error,o.payment_mode,
       (select status from prepaid_payments pp where pp.order_id=o.id order by created_at desc limit 1) prepaid_status
from orders o
join customers cu on cu.id=o.customer_id
left join addresses a on a.id=o.address_id
left join lateral (select provider,status,sent_at,opened_at,id from call_sessions
                   where order_id=o.id order by attempt desc, started_at desc limit 1) cs on true
left join deliveries d on d.order_id=o.id
"""


def _jsonish(value, default):
    if value is None:
        return default
    return json.loads(value) if isinstance(value, str) else value


def _order_json(r):
    items = _jsonish(r[13], [])
    for item in items:
        item["unit_price"] = str(item["unit_price"])
    return {
        "id": str(r[0]), "ref": str(r[0])[:6].upper(), "status": r[1], "total": str(r[2]),
        "risk_score": round(r[3], 2) if r[3] is not None else None, "risk_level": r[4],
        "created_at": r[5].isoformat(), "updated_at": r[6].isoformat(), "source": r[7],
        "customer_name": r[8] or "", "address": r[9] or "", "city": r[10], "area": r[11],
        "address_flags": _jsonish(r[12], []), "items": items, "reasons": _jsonish(r[14], []),
        "confirm": {"provider": r[15], "status": r[16],
                    "sent_at": r[17].isoformat() if r[17] else None,
                    "opened_at": r[18].isoformat() if r[18] else None,
                    "outcome": r[20]} if r[15] else None,
        "delivery": {"courier": r[21], "tracking_no": r[22], "mode": r[23], "outcome": r[24],
                     "booked_at": r[25].isoformat() if r[25] else None, "api": r[26],
                     "courier_status": r[27], "courier_status_at": r[28].isoformat() if r[28] else None,
                     "poll_error": r[29]} if r[21] else None,
        "payment_mode": r[30], "prepaid_status": r[31],
    }


def _load_order(cur, seller_id, order_id, lock=False):
    cur.execute(ORDER_SELECT + " where o.id=%s and o.seller_id=%s", (order_id, seller_id))
    row = cur.fetchone()
    if not row:
        _err(404, "not_found")
    return row


@router.get("/orders")
def list_orders(view: Literal["todo", "shipped", "done", "all"] = "todo",
                limit: int = Query(default=100, ge=1, le=300),
                seller_id=auth.SellerId, conn=Depends(get_db)):
    cur = conn.cursor()
    try:
        if view == "all":
            cur.execute(ORDER_SELECT + " where o.seller_id=%s order by o.created_at desc limit %s",
                        (seller_id, limit))
        else:
            cur.execute(ORDER_SELECT + " where o.seller_id=%s and o.status::text = any(%s) "
                        "order by o.created_at desc limit %s", (seller_id, list(VIEWS[view]), limit))
        orders = [_order_json(r) for r in cur.fetchall()]
        cur.execute("select status::text, count(*) from orders where seller_id=%s group by 1", (seller_id,))
        counts = dict(cur.fetchall())
        summary = {name: sum(counts.get(s, 0) for s in statuses) for name, statuses in VIEWS.items()}
        summary["ready"] = counts.get("cleared", 0) + counts.get("confirmed", 0)
        summary["waiting"] = counts.get("awaiting_confirmation", 0) + counts.get("needs_human", 0)
        return {"orders": orders, "counts": summary}
    finally:
        cur.close()


@router.get("/orders/{order_id}")
def order_detail(order_id: UUID, seller_id=auth.SellerId, conn=Depends(get_db)):
    cur = conn.cursor()
    try:
        order = _order_json(_load_order(cur, seller_id, order_id))
        order["phone"] = osvc.customer_phone(cur, order_id)
        cur.execute("select payload->>'to_status', created_at from events where correlation_id=%s "
                    "and type='order.status_changed' order by created_at", (order_id,))
        order["history"] = [{"status": s, "at": t.isoformat()} for s, t in cur.fetchall()]
        cur.execute("select raw_status, mapped, source, created_at from courier_events where order_id=%s "
                    "order by created_at desc limit 30", (order_id,))
        order["tracking"] = [{"status": s, "mapped": m, "source": src, "at": t.isoformat()}
                             for s, m, src, t in cur.fetchall()]
        import prepaid
        order["prepaid"] = prepaid.order_summary(cur, order_id)
        if order["delivery"] and order["delivery"]["api"]:
            import couriers
            cls = couriers.adapter_class(order["delivery"]["api"])
            order["delivery"]["can_label"] = bool(cls.CAN_LABEL or order["delivery"]["api"] == "leopards")
        return order
    finally:
        cur.close()


class ChatIn(BaseModel):
    text: str = Field(min_length=5, max_length=6000)


def _catalog(cur, seller_id, active_only=True):
    cur.execute("select id,name,name_ur,price,stock from products where seller_id=%s"
                + (" and active" if active_only else ""), (seller_id,))
    return [{"id": r[0], "name": r[1], "name_ur": r[2], "price": r[3], "stock": r[4]} for r in cur.fetchall()]


@router.post("/orders/parse-chat")
def parse_chat(payload: ChatIn, seller_id=auth.SellerId, conn=Depends(get_db)):
    if ai_enabled():
        rate_limit(f"ai-chat:{seller_id}", 120, 3600)
    cur = conn.cursor()
    try:
        draft = importers.parse_chat(payload.text, _catalog(cur, seller_id), cur=cur, seller_id=seller_id)
        conn.commit()
        return draft
    finally:
        cur.close()


class ItemIn(BaseModel):
    product_id: UUID
    qty: int = Field(ge=1, le=osvc.MAX_ITEM_QUANTITY)


class OrderIn(BaseModel):
    customer_name: str = Field(min_length=1, max_length=120)
    phone: str = Field(min_length=10, max_length=20)
    address: str = Field(min_length=1, max_length=400)
    items: list[ItemIn] = Field(min_length=1, max_length=osvc.MAX_LINES)
    source: Literal["paste", "manual"] = "manual"


def _order_error(exc):
    raise HTTPException(status_code=409 if exc.code in ("out_of_stock", "price_changed") else 422,
                        detail={"code": exc.code, **exc.detail})


@router.post("/orders")
def create_order(payload: OrderIn, seller_id=auth.SellerId, conn=Depends(get_db)):
    cur = conn.cursor()
    try:
        try:
            order_id, _lines, total = osvc.create_direct_order(
                cur, seller_id, payload.customer_name, payload.phone, payload.address,
                [i.model_dump() for i in payload.items], payload.source)
        except osvc.OrderError as exc:
            conn.rollback()
            _order_error(exc)
        conn.commit()
        return {"ok": True, "id": str(order_id), "total": str(total)}
    finally:
        cur.close()


def _status(cur, seller_id, order_id):
    cur.execute("select status from orders where id=%s and seller_id=%s", (order_id, seller_id))
    row = cur.fetchone()
    if not row:
        _err(404, "not_found")
    return row[0]


def ensure_link_session(cur, order_id):
    """The current confirmation link for an order, creating one if needed."""
    cur.execute("select id from call_sessions where order_id=%s and provider='link' and status='active' "
                "order by attempt desc limit 1", (order_id,))
    row = cur.fetchone()
    if row:
        return row[0]
    cur.execute("select coalesce(max(attempt),0)+1 from call_sessions where order_id=%s", (order_id,))
    attempt = cur.fetchone()[0]
    session_id = uuid4()
    token = osvc.link_token(session_id)
    from call_agent import order_context
    cur.execute(
        "insert into call_sessions (id,order_id,attempt,provider,status,token_hash,transcript) "
        "values (%s,%s,%s,'link','active',%s,%s)",
        (session_id, order_id, attempt, osvc.token_hash(token),
         Json({"context": order_context(cur, order_id), "transcript": []})))
    return session_id


@router.post("/orders/{order_id}/send-link")
def send_link(order_id: UUID, seller_id=auth.SellerId, conn=Depends(get_db)):
    """WhatsApp text and wa.me link for the seller to send from their own phone."""
    cur = conn.cursor()
    try:
        if _status(cur, seller_id, order_id) not in ("awaiting_confirmation", "needs_human"):
            _err(409, "not_waiting")
        session_id = ensure_link_session(cur, order_id)
        cur.execute("update call_sessions set sent_at=coalesce(sent_at, now()) where id=%s", (session_id,))
        row = _load_order(cur, seller_id, order_id)
        order = _order_json(row)
        cur.execute("select name,language from sellers where id=%s", (seller_id,))
        shop, language = cur.fetchone()
        url = osvc.link_url(osvc.link_token(session_id))
        text = osvc.confirm_message(language, order["customer_name"], shop, order["items"], order["total"], url)
        phone = osvc.customer_phone(cur, order_id)
        conn.commit()
        return {"url": url, "message": text,
                "whatsapp_url": osvc.whatsapp_link(phone, text) if phone else None}
    finally:
        cur.close()


class DecisionIn(BaseModel):
    decision: Literal["confirm", "cancel"]


@router.post("/orders/{order_id}/decision")
def decide(order_id: UUID, payload: DecisionIn, seller_id=auth.SellerId, conn=Depends(get_db)):
    cur = conn.cursor()
    try:
        status = _status(cur, seller_id, order_id)
        allowed = ("awaiting_confirmation", "needs_human") if payload.decision == "confirm" \
            else ("awaiting_confirmation", "needs_human", "cleared", "confirmed")
        if status not in allowed:
            _err(409, "wrong_status", status=status)
        handle_now(cur, ev.SellerDecision(
            seller_id=seller_id, correlation_id=order_id, order_id=order_id, decision=payload.decision,
            idempotency_key=f"sd-{order_id}-{payload.decision}"))
        conn.commit()
        return {"ok": True, "status": _status(cur, seller_id, order_id)}
    finally:
        cur.close()


class ShipIn(BaseModel):
    courier_name: str | None = Field(default=None, max_length=60)
    tracking_no: str | None = Field(default=None, max_length=60)


def _ship(cur, seller_id, order_id, courier_name=None, tracking_no=None):
    import couriers
    try:
        handle_now(cur, ev.ShipRequested(
            seller_id=seller_id, correlation_id=order_id, order_id=order_id,
            courier_name=courier_name, tracking_no=tracking_no, idempotency_key=f"ship-{order_id}"))
    except couriers.CourierError as exc:
        _err(502, "courier_failed", reason=str(exc)[:200])


@router.post("/orders/{order_id}/ship")
def ship(order_id: UUID, payload: ShipIn | None = None, seller_id=auth.SellerId, conn=Depends(get_db)):
    payload = payload or ShipIn()
    cur = conn.cursor()
    try:
        status = _status(cur, seller_id, order_id)
        if status not in ("cleared", "confirmed"):
            _err(409, "wrong_status", status=status)
        _ship(cur, seller_id, order_id, payload.courier_name, payload.tracking_no)
        conn.commit()
        return {"ok": True, "status": _status(cur, seller_id, order_id),
                "usage": billing.month_usage(cur, seller_id)}
    finally:
        cur.close()


@router.post("/orders/ship-ready")
def ship_ready(seller_id=auth.SellerId, conn=Depends(get_db)):
    cur = conn.cursor()
    try:
        cur.execute("select id from orders where seller_id=%s and status in ('cleared','confirmed') "
                    "order by created_at limit 100", (seller_id,))
        ids = [r[0] for r in cur.fetchall()]
        for order_id in ids:
            _ship(cur, seller_id, order_id)
        conn.commit()
        return {"ok": True, "shipped": len(ids), "usage": billing.month_usage(cur, seller_id)}
    finally:
        cur.close()


class OutcomeIn(BaseModel):
    outcome: Literal["delivered", "returned", "refused"]


@router.post("/orders/{order_id}/outcome")
def outcome(order_id: UUID, payload: OutcomeIn, seller_id=auth.SellerId, conn=Depends(get_db)):
    cur = conn.cursor()
    try:
        status = _status(cur, seller_id, order_id)
        if status != "dispatched":
            _err(409, "wrong_status", status=status)
        handle_now(cur, ev.DeliveryOutcome(
            seller_id=seller_id, correlation_id=order_id, order_id=order_id, outcome=payload.outcome,
            source="seller", idempotency_key=f"do-{order_id}"))
        conn.commit()
        return {"ok": True, "status": _status(cur, seller_id, order_id)}
    finally:
        cur.close()


# ---------- usage and results ----------
@router.get("/usage")
def usage(seller_id=auth.SellerId, conn=Depends(get_db)):
    cur = conn.cursor()
    try:
        return {"month": billing.month_usage(cur, seller_id), "plan": billing.plan(),
                "history": billing.history(cur, seller_id)}
    finally:
        cur.close()


@router.get("/results")
def results(seller_id=auth.SellerId, conn=Depends(get_db)):
    """Only measured numbers, plus the seller's own baseline where they gave one."""
    cur = conn.cursor()
    try:
        cur.execute(
            "select count(*), "
            "count(*) filter (where status='delivered'), "
            "count(*) filter (where status in ('refused','returned')), "
            "count(*) filter (where status in ('dispatched','delivered','refused','returned')), "
            "count(*) filter (where status='cancelled') "
            "from orders where seller_id=%s", (seller_id,))
        total, delivered, returned, shipped, cancelled = cur.fetchone()
        cur.execute(
            "select count(*) filter (where cs.sent_at is not null), "
            "count(*) filter (where cs.opened_at is not null), "
            "count(*) filter (where cs.status='completed' and cc.outcome is not null) "
            "from call_sessions cs join orders o on o.id=cs.order_id "
            "left join confirmation_calls cc on cc.order_id=cs.order_id and cc.attempt=cs.attempt "
            "where o.seller_id=%s and cs.provider='link'", (seller_id,))
        sent, opened, answered = cur.fetchone()
        cur.execute(
            "select count(*) from confirmation_calls cc join orders o on o.id=cc.order_id "
            "where o.seller_id=%s and cc.outcome='cancelled'", (seller_id,))
        cancelled_by_customer = cur.fetchone()[0]
        cur.execute("select baseline_return_pct,return_cost_rs,created_at,first_order_at "
                    "from sellers where id=%s", (seller_id,))
        baseline, return_cost, created, first = cur.fetchone()
        cur.execute("select source, count(*) from orders where seller_id=%s group by 1", (seller_id,))
        by_source = dict(cur.fetchall())
        completed = delivered + returned
        import prepaid
        prepaid_stats = prepaid.stats(cur, seller_id)
        return {
            "orders": total, "by_source": by_source, "shipped": shipped, "delivered": delivered,
            "returned_or_refused": returned, "cancelled": cancelled,
            "cancelled_by_customer_before_shipping": cancelled_by_customer,
            "return_rate_pct": round(100 * returned / completed, 1) if completed else None,
            "completed_deliveries": completed,
            "baseline_return_pct": float(baseline) if baseline is not None else None,
            "links": {"sent": sent, "opened": opened, "answered": answered},
            "return_cost_rs": return_cost,
            # Estimate from the seller's own cost per return; null until they enter it.
            "estimated_saved_rs": cancelled_by_customer * return_cost if return_cost else None,
            "minutes_to_first_order": round((first - created).total_seconds() / 60, 1) if first else None,
            "prepaid": prepaid_stats,
        }
    finally:
        cur.close()


# ---------- AI chat inbox (questions the AI could not answer) ----------
@router.get("/inbox")
def inbox(seller_id=auth.SellerId, conn=Depends(get_db)):
    cur = conn.cursor()
    try:
        cur.execute(
            "select c.id,cu.name,c.handoff_mode,c.handoff_reason,c.handoff_requested_at,"
            "(select max(created_at) from messages m where m.conversation_id=c.id) "
            "from conversations c join customers cu on cu.id=c.customer_id "
            "where c.seller_id=%s and c.handoff_mode in ('pending','human') "
            "order by c.handoff_requested_at desc nulls last limit 100", (seller_id,))
        return {"conversations": [
            {"id": str(r[0]), "customer": r[1] or "", "mode": r[2], "reason": r[3] or "",
             "requested_at": r[4].isoformat() if r[4] else None,
             "latest_at": r[5].isoformat() if r[5] else None} for r in cur.fetchall()]}
    finally:
        cur.close()


def _own_conversation(cur, seller_id, conversation_id):
    cur.execute("select handoff_mode from conversations where id=%s and seller_id=%s",
                (conversation_id, seller_id))
    row = cur.fetchone()
    if not row:
        _err(404, "not_found")
    return row[0]


@router.get("/inbox/{conversation_id}")
def inbox_thread(conversation_id: UUID, seller_id=auth.SellerId, conn=Depends(get_db)):
    cur = conn.cursor()
    try:
        mode = _own_conversation(cur, seller_id, conversation_id)
        cur.execute("select direction,body,created_at from messages where conversation_id=%s "
                    "order by created_at,id limit 300", (conversation_id,))
        return {"mode": mode, "messages": [
            {"direction": d, "body": b or "", "at": t.isoformat()} for d, b, t in cur.fetchall()]}
    finally:
        cur.close()


class ReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)


@router.post("/inbox/{conversation_id}/{action}")
def inbox_action(conversation_id: UUID, action: Literal["takeover", "reply", "resume"],
                 payload: ReplyIn | None = None, seller_id=auth.SellerId, conn=Depends(get_db)):
    cur = conn.cursor()
    try:
        mode = _own_conversation(cur, seller_id, conversation_id)
        common = dict(seller_id=seller_id, correlation_id=conversation_id, conversation_id=conversation_id,
                      idempotency_key=f"seller-{action}-{conversation_id}-{uuid4()}")
        if action == "takeover":
            event = ev.HumanTakeover(**common)
        elif action == "resume":
            event = ev.HumanResume(**common)
        else:
            if mode != "human":
                _err(409, "take_over_first")
            if not payload or not payload.text.strip():
                _err(422, "text_required")
            event = ev.HumanReply(**common, text=payload.text.strip())
        handle_now(cur, event)
        conn.commit()
        return {"ok": True, "mode": _own_conversation(cur, seller_id, conversation_id)}
    finally:
        cur.close()
