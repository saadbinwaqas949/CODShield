"""Customer-facing API: the shop order link, the confirmation link, product photos.
No sign-in. Each endpoint reveals only what its link holder needs."""
import json
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

import orders_service as osvc
from call_agent import finish_call
from deps import client_ip, get_db, rate_limit

router = APIRouter()


def _seller_by_slug(cur, slug):
    if not slug or len(slug) > 40:
        raise HTTPException(status_code=404, detail="shop_not_found")
    cur.execute("select id,name,language from sellers where slug=%s", (slug,))
    row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="shop_not_found")
    return row


@router.get("/api/shop/{slug}")
def shop(slug: str, conn=Depends(get_db)):
    cur = conn.cursor()
    try:
        seller_id, name, language = _seller_by_slug(cur, slug)
        cur.execute("select id,name,name_ur,price,description,image_urls,stock>0 from products "
                    "where seller_id=%s and active order by stock>0 desc, name", (seller_id,))
        products = [{"id": str(r[0]), "name": r[1], "name_ur": r[2], "price": str(r[3]),
                     "description": r[4] or "", "image": (r[5] or [None])[0], "in_stock": r[6]}
                    for r in cur.fetchall()]
        return {"shop_name": name, "language": language, "products": products}
    finally:
        cur.close()


class CartItem(BaseModel):
    product_id: UUID
    qty: int = Field(ge=1, le=osvc.MAX_ITEM_QUANTITY)


class QuoteIn(BaseModel):
    items: list[CartItem] = Field(min_length=1, max_length=osvc.MAX_LINES)


class ShopOrderIn(QuoteIn):
    customer_name: str = Field(min_length=1, max_length=120)
    phone: str = Field(min_length=10, max_length=20)
    address: str = Field(min_length=1, max_length=400)
    expected_total: Decimal
    website: str = ""  # left empty by people; bots fill it in


def _quote_json(lines, total):
    return {"lines": [{"product_id": str(l["product_id"]), "name": l["name"], "name_ur": l["name_ur"],
                       "qty": l["qty"], "unit_price": str(l["unit_price"]),
                       "line_total": str(l["line_total"])} for l in lines],
            "total": str(total)}


def _shop_error(exc):
    status = 409 if exc.code in ("out_of_stock", "price_changed") else 422
    raise HTTPException(status_code=status, detail={"code": exc.code, **exc.detail})


@router.post("/api/shop/{slug}/quote")
def quote(slug: str, payload: QuoteIn, request: Request, conn=Depends(get_db)):
    rate_limit(f"quote:{client_ip(request)}", 60, 600)
    cur = conn.cursor()
    try:
        seller_id, _, _ = _seller_by_slug(cur, slug)
        try:
            lines, total = osvc.quote_items(cur, seller_id, [i.model_dump() for i in payload.items])
        except osvc.OrderError as exc:
            _shop_error(exc)
        return _quote_json(lines, total)
    finally:
        cur.close()


@router.post("/api/shop/{slug}/order")
def place_order(slug: str, payload: ShopOrderIn, request: Request, conn=Depends(get_db)):
    rate_limit(f"shop-order:{client_ip(request)}", 6, 600)
    if payload.website:
        raise HTTPException(status_code=422, detail={"code": "rejected"})
    cur = conn.cursor()
    try:
        seller_id, _, _ = _seller_by_slug(cur, slug)
        try:
            order_id, lines, total = osvc.create_direct_order(
                cur, seller_id, payload.customer_name, payload.phone, payload.address,
                [i.model_dump() for i in payload.items], "shop_link", expected_total=payload.expected_total)
        except osvc.OrderError as exc:
            conn.rollback()
            if exc.code == "price_changed":
                lines, total = osvc.quote_items(cur, seller_id, [i.model_dump() for i in payload.items])
                raise HTTPException(status_code=409, detail={"code": "price_changed",
                                                             "quote": _quote_json(lines, total)})
            _shop_error(exc)
        conn.commit()
        return {"ok": True, "ref": str(order_id)[:6].upper(), "total": str(total)}
    finally:
        cur.close()


# ---------- confirmation link ----------
def _link_session(cur, token, lock=False):
    if not token or len(token) > 64:
        return None
    cur.execute(
        "select cs.id,cs.order_id,cs.attempt,cs.status,o.seller_id,o.status,s.name,s.language,"
        "cu.name,a.raw_text,o.total_amount "
        "from call_sessions cs join orders o on o.id=cs.order_id join sellers s on s.id=o.seller_id "
        "join customers cu on cu.id=o.customer_id left join addresses a on a.id=o.address_id "
        "where cs.token_hash=%s and cs.provider='link'" + (" for update of cs" if lock else ""),
        (osvc.token_hash(token),))
    return cur.fetchone()


@router.get("/api/confirm/{token}")
def confirm_info(token: str, request: Request, conn=Depends(get_db)):
    rate_limit(f"confirm:{client_ip(request)}", 60, 600)
    cur = conn.cursor()
    try:
        row = _link_session(cur, token)
        if not row:
            raise HTTPException(status_code=404, detail="link_not_found")
        session_id, order_id, attempt, session_status, _, order_status, shop, language, name, address, total = row
        cur.execute("update call_sessions set opened_at=coalesce(opened_at, now()) where id=%s", (session_id,))
        cur.execute("select p.name,p.name_ur,oi.qty,oi.unit_price from order_items oi "
                    "join products p on p.id=oi.product_id where oi.order_id=%s order by p.name", (order_id,))
        items = [{"name": n, "name_ur": nu, "qty": q, "unit_price": str(u)} for n, nu, q, u in cur.fetchall()]
        cur.execute("select outcome from confirmation_calls where order_id=%s and attempt=%s",
                    (order_id, attempt))
        answer = cur.fetchone()
        import prepaid
        offer = prepaid.offer(cur, order_id) if session_status == "active" else None
        conn.commit()
        return {"shop_name": shop, "language": language, "customer_name": name or "",
                "items": items, "total": str(total), "address": address or "",
                "state": "open" if session_status == "active" else "closed",
                "answer": answer[0] if answer else None, "order_status": order_status,
                "prepaid": offer}
    finally:
        cur.close()


class ConfirmIn(BaseModel):
    answer: Literal["confirm", "cancel", "change_address"]
    new_address: str | None = Field(default=None, max_length=400)
    no_calls: bool = False


@router.post("/api/confirm/{token}")
def confirm_answer(token: str, payload: ConfirmIn, request: Request, conn=Depends(get_db)):
    rate_limit(f"confirm-answer:{client_ip(request)}", 20, 600)
    cur = conn.cursor()
    try:
        row = _link_session(cur, token, lock=True)
        if not row:
            raise HTTPException(status_code=404, detail="link_not_found")
        session_id, order_id, attempt, session_status, seller_id = row[:5]
        if session_status != "active":
            raise HTTPException(status_code=409, detail="link_closed")
        new_address = " ".join((payload.new_address or "").split())
        if payload.answer == "change_address" and len(new_address) < 8:
            raise HTTPException(status_code=422, detail="address_required")
        if payload.no_calls:
            cur.execute("update customers set no_calls=true where id=(select customer_id from orders where id=%s)",
                        (order_id,))
        outcome = {"confirm": "confirmed", "cancel": "cancelled", "change_address": "changed_address"}[payload.answer]
        session = {"id": session_id, "order_id": order_id, "attempt": attempt, "seller_id": seller_id,
                   "transcript": [{"role": "customer", "text": f"link:{payload.answer}"}]}
        finish_call(cur, session, outcome, new_address or None)
        conn.commit()
        return {"ok": True, "answer": outcome}
    finally:
        cur.close()


# ---------- product photos ----------
@router.get("/img/{image_hex}")
def image(image_hex: str, conn=Depends(get_db)):
    try:
        image_id = UUID(hex=image_hex)
    except ValueError:
        raise HTTPException(status_code=404, detail="not_found")
    cur = conn.cursor()
    try:
        cur.execute("select content_type,data from product_images where id=%s", (image_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="not_found")
        return Response(bytes(row[1]), media_type=row[0],
                        headers={"Cache-Control": "public, max-age=31536000, immutable"})
    finally:
        cur.close()
