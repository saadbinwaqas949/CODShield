"""Orders that do not come through the AI chat: the shop order link, a pasted chat,
or the seller typing it in. Prices and stock always come from locked product rows."""
import base64
import hashlib
import hmac
from decimal import Decimal
from urllib.parse import quote
from uuid import UUID, uuid4

import psycopg2

import events as ev
from config import hash_salt, public_base_url
from db import save_event
from gateway import hash_phone
from phone_crypto import decrypt_phone, encrypt_phone, normalize_phone_pk

MAX_ITEM_QUANTITY = 20
MAX_LINES = 20
SOURCES = {"shop_link", "chat_link", "paste", "manual", "sheet"}


class OrderError(ValueError):
    """A problem the customer or seller can fix. `code` is a stable key for the UI."""

    def __init__(self, code, detail=None):
        super().__init__(code)
        self.code = code
        self.detail = detail or {}


def _merge_lines(items):
    merged = {}
    if not isinstance(items, list) or not items:
        raise OrderError("no_items")
    if len(items) > MAX_LINES:
        raise OrderError("too_many_items")
    for item in items:
        try:
            product_id = UUID(str(item["product_id"]))
            qty = int(item["qty"])
        except (KeyError, TypeError, ValueError):
            raise OrderError("bad_item")
        if qty <= 0:
            continue
        merged[product_id] = merged.get(product_id, 0) + qty
        if merged[product_id] > MAX_ITEM_QUANTITY:
            raise OrderError("qty_limit", {"max": MAX_ITEM_QUANTITY})
    if not merged:
        raise OrderError("no_items")
    return merged


def quote_items(cur, seller_id, items, lock=False):
    """Price a cart from the database. Raises OrderError if a product is missing or short."""
    merged = _merge_lines(items)
    lines, short = [], []
    # Lock in a stable order so two carts cannot deadlock.
    for product_id in sorted(merged, key=str):
        qty = merged[product_id]
        cur.execute(
            "select id,name,name_ur,price,stock from products where id=%s and seller_id=%s"
            + (" for update" if lock else ""), (product_id, seller_id))
        row = cur.fetchone()
        if not row:
            raise OrderError("unknown_product")
        pid, name, name_ur, price, stock = row
        if stock < qty:
            short.append({"product_id": str(pid), "name": name, "name_ur": name_ur, "stock": stock})
            continue
        price = Decimal(str(price))
        lines.append({"product_id": pid, "name": name, "name_ur": name_ur, "qty": qty,
                      "unit_price": price, "line_total": price * qty, "stock": stock})
    if short:
        raise OrderError("out_of_stock", {"items": short})
    total = sum((line["line_total"] for line in lines), Decimal("0"))
    return lines, total


def upsert_customer(cur, seller_id, phone, name):
    normalized = normalize_phone_pk(phone)
    phone_hash = hash_phone(normalized)
    enc = psycopg2.Binary(encrypt_phone(normalized))
    cur.execute("select id from customers where seller_id=%s and phone_hash=%s",
                (seller_id, phone_hash))
    row = cur.fetchone()
    if row:
        cur.execute("update customers set name=coalesce(%s,name), phone_enc=%s where id=%s",
                    (name, enc, row[0]))
        return row[0]
    customer_id = uuid4()
    cur.execute("insert into customers (id,seller_id,phone_hash,phone_enc,name) "
                "values (%s,%s,%s,%s,%s)", (customer_id, seller_id, phone_hash, enc, name))
    return customer_id


def clean_text(value, limit):
    return " ".join(str(value or "").split())[:limit]


def create_direct_order(cur, seller_id, customer_name, phone, address, items, source,
                        expected_total=None):
    """Create an order and queue it for address cleaning and risk scoring.

    If `expected_total` is given (the read-back the customer saw) and the price
    changed since, nothing is created and the caller must show the new quote."""
    if source not in SOURCES:
        raise OrderError("bad_source")
    customer_name = clean_text(customer_name, 120)
    address = clean_text(address, 400)
    if not customer_name:
        raise OrderError("name_required")
    if len(address) < 8:
        raise OrderError("address_required")
    try:
        normalize_phone_pk(phone)
    except ValueError:
        raise OrderError("phone_invalid")
    lines, total = quote_items(cur, seller_id, items, lock=True)
    if expected_total is not None and Decimal(str(expected_total)) != total:
        raise OrderError("price_changed", {"total": str(total)})

    customer_id = upsert_customer(cur, seller_id, phone, customer_name)
    address_id, order_id = uuid4(), uuid4()
    for line in lines:
        cur.execute("update products set stock=stock-%s where id=%s and stock>=%s",
                    (line["qty"], line["product_id"], line["qty"]))
        if cur.rowcount != 1:
            raise OrderError("out_of_stock", {"items": [{"name": line["name"]}]})
    cur.execute("insert into addresses (id,customer_id,raw_text) values (%s,%s,%s)",
                (address_id, customer_id, address))
    cur.execute("insert into orders (id,seller_id,customer_id,address_id,source,total_amount) "
                "values (%s,%s,%s,%s,%s,%s)",
                (order_id, seller_id, customer_id, address_id, source, total))
    for line in lines:
        cur.execute("insert into order_items (order_id,product_id,qty,unit_price) values (%s,%s,%s,%s)",
                    (order_id, line["product_id"], line["qty"], line["unit_price"]))
    cur.execute("update sellers set first_order_at=now() where id=%s and first_order_at is null",
                (seller_id,))
    save_event(cur, ev.OrderCreated(
        seller_id=seller_id, correlation_id=order_id, idempotency_key=f"oc-{order_id}",
        order_id=order_id, customer_id=customer_id,
        items=[ev.OrderLine(product_id=line["product_id"], qty=line["qty"],
                            unit_price=float(line["unit_price"])) for line in lines],
        total_amount=float(total), raw_address=address))
    return order_id, lines, total


# ---------- confirmation links ----------
def link_token(session_id) -> str:
    """Derived from the session id with the server secret, so the seller's app can
    show the link again without the database storing it."""
    mac = hmac.new(hash_salt().encode(), b"confirm-link:" + UUID(str(session_id)).bytes,
                   hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac[:24]).decode().rstrip("=")


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def link_url(token: str) -> str:
    return f"{public_base_url()}/c/{token}"


def _derived_token(label: bytes, value) -> str:
    mac = hmac.new(hash_salt().encode(), label + UUID(str(value)).bytes, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac[:24]).decode().rstrip("=")


def track_token(order_id) -> str:
    """Customer tracking page token (/t/<token>), derived like confirmation links."""
    return _derived_token(b"track-page:", order_id)


def track_url(order_id) -> str:
    return f"{public_base_url()}/t/{track_token(order_id)}"


def hook_token(integration_id) -> str:
    """Secret part of a seller's courier webhook address."""
    return _derived_token(b"courier-hook:", integration_id)


def items_text(lines, language):
    parts = []
    for line in lines:
        name = (line.get("name_ur") if language == "ur" else None) or line.get("name")
        parts.append(f"{line['qty']} x {name}")
    return ", ".join(parts)


def confirm_message(language, customer_name, shop, lines, total, url):
    items = items_text(lines, language)
    total = f"{Decimal(str(total)):,.0f}"
    if language == "ur":
        return (f"السلام علیکم {customer_name}! {shop} سے آپ کا آرڈر: {items}۔ "
                f"کل رقم Rs {total} (کیش آن ڈیلیوری)۔ آرڈر کی تصدیق کے لیے یہ لنک کھولیں: {url}")
    if language == "en":
        return (f"Hello {customer_name}! Your order from {shop}: {items}. "
                f"Total Rs {total} (cash on delivery). Please open this link to confirm your order: {url}")
    return (f"Assalam o alaikum {customer_name}! {shop} se aap ka order: {items}. "
            f"Kul Rs {total} (cash on delivery). Order pakka karne ke liye yeh link kholein: {url}")


def whatsapp_link(phone_e164: str, text: str) -> str:
    return f"https://wa.me/{phone_e164.lstrip('+')}?text={quote(text)}"


def customer_phone(cur, order_id):
    """Decrypt the customer's phone for the order's own seller (never logged)."""
    cur.execute("select c.phone_enc from orders o join customers c on c.id=o.customer_id "
                "where o.id=%s", (order_id,))
    row = cur.fetchone()
    if not row or not row[0]:
        return None
    try:
        return decrypt_phone(row[0])
    except Exception:
        return None
