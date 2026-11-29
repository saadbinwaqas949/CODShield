"""Two-way product and order sync as plain rows, shared by CSV files and Google Sheets.

Products: the sheet may change name, Urdu name, price, stock and shown/hidden, and add
new products (rows without an id). Prices and stock still live in our database: a sheet
edit is the seller changing their own rows, applied through the same checks as the app.
Orders: our database is the source of truth for status. A sheet may (a) add a tracking
number or courier to a dispatched order, (b) mark a dispatched order delivered, returned
or refused, and (c) add new orders (rows without a ref; items like "2 x Khussa; 1 x Lawn
suit"), priced from our product rows. Nothing is ever deleted from a sheet.
CSV export cells that start with = + - @ get a leading apostrophe so a spreadsheet does
not run them as formulas.
"""
import csv
import io
import re
from decimal import Decimal, InvalidOperation

import events as ev
import orders_service as osvc

PRODUCT_COLUMNS = ["id", "name", "name_ur", "price", "stock", "active"]
ORDER_COLUMNS = ["ref", "created", "status", "customer", "phone", "address", "city", "items", "total",
                 "payment", "courier", "tracking", "outcome"]
OUTCOMES = ("delivered", "returned", "refused")
MAX_ROWS = 2000


def _yes(value):
    return str(value).strip().lower() in ("1", "yes", "y", "true", "haan", "ہاں", "active", "shown")


def product_rows(cur, seller_id):
    cur.execute("select id,name,name_ur,price,stock,active from products where seller_id=%s order by name",
                (seller_id,))
    return [{"id": str(r[0]), "name": r[1], "name_ur": r[2] or "", "price": f"{r[3]:.2f}", "stock": str(r[4]),
             "active": "yes" if r[5] else "no"} for r in cur.fetchall()]


def order_rows(cur, seller_id, with_phone=True):
    cur.execute(
        "select o.id,o.created_at,o.status,cu.name,a.raw_text,a.city,o.total_amount,o.payment_mode,"
        "d.courier,d.tracking_no,(select string_agg(oi.qty || ' x ' || p.name, '; ' order by p.name) "
        "from order_items oi join products p on p.id=oi.product_id where oi.order_id=o.id) "
        "from orders o join customers cu on cu.id=o.customer_id left join addresses a on a.id=o.address_id "
        "left join deliveries d on d.order_id=o.id where o.seller_id=%s order by o.created_at desc limit %s",
        (seller_id, MAX_ROWS))
    rows = []
    for oid, created, status, name, addr, city, total, payment, courier, tracking, items in cur.fetchall():
        rows.append({"ref": str(oid)[:6].upper(), "created": created.strftime("%Y-%m-%d %H:%M"), "status": status,
                     "customer": name or "", "phone": (osvc.customer_phone(cur, oid) or "") if with_phone else "",
                     "address": addr or "", "city": city or "", "items": items or "", "total": f"{total:.2f}",
                     "payment": payment, "courier": courier or "", "tracking": tracking or "",
                     "outcome": status if status in OUTCOMES else ""})
    return rows


def _cell(value):
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


def to_csv(columns, rows) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(columns)
    for row in rows:
        writer.writerow([_cell(row.get(c, "")) for c in columns])
    return out.getvalue()


def table(rows_2d):
    """[[header...], [values...]] -> list of dicts with lower-case keys (sheet or CSV)."""
    if not rows_2d:
        return []
    header = [re.sub(r"[^a-z_]", "", str(h).strip().lower().replace(" ", "_")) for h in rows_2d[0]]
    out = []
    for raw in rows_2d[1:MAX_ROWS + 1]:
        cells = [str(c).strip() for c in raw] + [""] * max(0, len(header) - len(raw))
        if not any(cells):
            continue
        row = {h: cells[i] for i, h in enumerate(header) if h}
        out.append({k: (v[1:] if v.startswith("'") and v[1:2] in ("=", "+", "-", "@") else v) for k, v in row.items()})
    return out


def parse_csv(text: str):
    return table(list(csv.reader(io.StringIO(text.lstrip("﻿")))))


# ---------- products ----------
def _clean_product(row, errors, line):
    name = " ".join(str(row.get("name", "")).split())[:200]
    if not name:
        errors.append({"line": line, "error": "name_required"})
        return None
    try:
        price = Decimal(str(row.get("price", "")).replace(",", "").replace("Rs", "").strip())
        if price <= 0 or price > Decimal("10000000"):
            raise InvalidOperation
    except InvalidOperation:
        errors.append({"line": line, "error": "bad_price", "name": name})
        return None
    stock_text = str(row.get("stock", "")).strip() or "0"
    if not stock_text.isdigit() or int(stock_text) > 1_000_000:
        errors.append({"line": line, "error": "bad_stock", "name": name})
        return None
    active = _yes(row["active"]) if str(row.get("active", "")).strip() else True
    return {"name": name, "name_ur": " ".join(str(row.get("name_ur", "")).split())[:200] or None,
            "price": price.quantize(Decimal("0.01")), "stock": int(stock_text), "active": active}


def plan_products(cur, seller_id, rows):
    cur.execute("select id,name,name_ur,price,stock,active from products where seller_id=%s", (seller_id,))
    current = {str(r[0]): {"name": r[1], "name_ur": r[2], "price": r[3], "stock": r[4], "active": r[5]}
               for r in cur.fetchall()}
    by_name = {v["name"].lower(): k for k, v in current.items()}
    plan = {"create": [], "update": [], "errors": []}
    for i, row in enumerate(rows, start=2):
        clean = _clean_product(row, plan["errors"], i)
        if not clean:
            continue
        pid = row.get("id", "").strip()
        if pid and pid not in current:
            plan["errors"].append({"line": i, "error": "unknown_id", "name": clean["name"]})
            continue
        pid = pid or by_name.get(clean["name"].lower())
        if not pid:
            plan["create"].append(clean)
            continue
        old = current[pid]
        changes = {k: [str(old[k]) if old[k] is not None else "", str(v) if v is not None else ""]
                   for k, v in clean.items() if (old[k] or None) != (v or None) and not (k == "name_ur" and not v)}
        if changes:
            plan["update"].append({"id": pid, "name": old["name"], "changes": changes, "values": clean})
    return plan


def apply_products(cur, seller_id, plan):
    for p in plan["create"]:
        cur.execute("insert into products (seller_id,name,name_ur,price,stock,active) values (%s,%s,%s,%s,%s,%s)",
                    (seller_id, p["name"], p["name_ur"], p["price"], p["stock"], p["active"]))
    for u in plan["update"]:
        v = u["values"]
        cur.execute("update products set name=%s, name_ur=coalesce(%s,name_ur), price=%s, stock=%s, active=%s "
                    "where id=%s and seller_id=%s",
                    (v["name"], v["name_ur"], v["price"], v["stock"], v["active"], u["id"], seller_id))
    return {"created": len(plan["create"]), "updated": len(plan["update"])}


# ---------- orders ----------
ITEM_RE = re.compile(r"^\s*(?:(\d{1,2})\s*[x×*]\s*(.+?)|(.+?)\s*[x×*]\s*(\d{1,2}))\s*$", re.I)


def parse_items(text, products):
    """'2 x Khussa; Lawn suit x 1' -> [{"product_id", "qty"}] using exact product names."""
    by_name = {p["name"].lower(): p for p in products}
    by_name.update({(p["name_ur"] or "").lower(): p for p in products if p["name_ur"]})
    items, unknown = [], []
    for part in re.split(r"[;\n،]", text or ""):
        if not part.strip():
            continue
        m = ITEM_RE.match(part)
        qty, name = (int(m.group(1)), m.group(2)) if m and m.group(1) else (int(m.group(4)), m.group(3)) if m else (1, part)
        product = by_name.get(" ".join(name.split()).lower())
        if not product:
            unknown.append(name.strip()[:60])
        else:
            items.append({"product_id": product["id"], "qty": qty})
    return items, unknown


def _find_order(cur, seller_id, ref):
    ref = re.sub(r"[^0-9A-Fa-f]", "", ref or "").lower()
    if len(ref) != 6:
        return None
    cur.execute("select o.id,o.status,d.tracking_no,d.courier from orders o left join deliveries d on d.order_id=o.id "
                "where o.seller_id=%s and o.id::text like %s", (seller_id, ref + "%"))
    rows = cur.fetchall()
    return rows[0] if len(rows) == 1 else None


def plan_orders(cur, seller_id, rows, previous=None):
    """previous: {ref: {"tracking", "courier", "outcome"}} from the last sheet sync; when
    given, only cells that changed since then count as edits (CSV passes None)."""
    cur.execute("select id,name,name_ur from products where seller_id=%s and active", (seller_id,))
    products = [{"id": r[0], "name": r[1], "name_ur": r[2]} for r in cur.fetchall()]
    plan = {"create": [], "update": [], "errors": []}
    for i, row in enumerate(rows, start=2):
        ref = row.get("ref", "").strip()
        if ref:
            found = _find_order(cur, seller_id, ref)
            if not found:
                plan["errors"].append({"line": i, "error": "unknown_ref", "ref": ref})
                continue
            order_id, status, tracking, courier = found
            before = (previous or {}).get(ref.upper())
            change = {}
            new_tracking = " ".join(row.get("tracking", "").split())[:60]
            new_courier = " ".join(row.get("courier", "").split())[:60]
            outcome = row.get("outcome", "").strip().lower()
            edited = (lambda key, value: before is None or before.get(key, "") != value)
            if new_tracking and new_tracking != (tracking or "") and edited("tracking", new_tracking):
                change["tracking"] = new_tracking
            if new_courier and new_courier != (courier or "") and edited("courier", new_courier):
                change["courier"] = new_courier
            if outcome and outcome != status and edited("outcome", outcome):
                if outcome not in OUTCOMES:
                    plan["errors"].append({"line": i, "error": "bad_outcome", "ref": ref})
                    continue
                if status != "dispatched":
                    plan["errors"].append({"line": i, "error": "not_dispatched", "ref": ref})
                    continue
                change["outcome"] = outcome
            if (change.get("tracking") or change.get("courier")) and status != "dispatched":
                plan["errors"].append({"line": i, "error": "not_dispatched", "ref": ref})
                continue
            if change:
                plan["update"].append({"ref": ref.upper(), "order_id": order_id, **change})
            continue
        if not any(row.get(k) for k in ("customer", "phone", "address", "items")):
            continue
        items, unknown = parse_items(row.get("items", ""), products)
        if unknown or not items:
            plan["errors"].append({"line": i, "error": "unknown_items", "items": unknown})
            continue
        plan["create"].append({"line": i, "customer": row.get("customer", ""), "phone": row.get("phone", ""),
                               "address": row.get("address", ""), "items": items})
    return plan


def apply_orders(cur, seller_id, plan):
    from worker import handle_now
    created, updated, errors = [], 0, list(plan["errors"])
    for new in plan["create"]:
        cur.execute("savepoint sheet_row")
        try:
            order_id, _, _ = osvc.create_direct_order(cur, seller_id, new["customer"], new["phone"], new["address"],
                                                      new["items"], "sheet")
            cur.execute("release savepoint sheet_row")
            created.append(str(order_id)[:6].upper())
        except osvc.OrderError as exc:
            cur.execute("rollback to savepoint sheet_row")
            errors.append({"line": new["line"], "error": exc.code})
    for u in plan["update"]:
        if u.get("tracking") or u.get("courier"):
            cur.execute("update deliveries set tracking_no=coalesce(%s,tracking_no), courier=coalesce(%s,courier), "
                        "updated_at=now() where order_id=%s", (u.get("tracking"), u.get("courier"), u["order_id"]))
        if u.get("outcome"):
            handle_now(cur, ev.DeliveryOutcome(
                seller_id=seller_id, correlation_id=u["order_id"], order_id=u["order_id"], outcome=u["outcome"],
                source="seller", reason="from sheet", idempotency_key=f"do-{u['order_id']}"))
        updated += 1
    return {"created": created, "updated": updated, "errors": errors}
