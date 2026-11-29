"""Demo: a first-time seller from sign-up to a shipped, delivered order.

    python run.py --demo            # terminal 1 (local throwaway database)
    python scripts/demo.py          # terminal 2

It talks to the server over HTTP like a phone would. It refuses to run against
anything but localhost unless --allow-remote is given, so it never fills a real
deployment with test shops. All phones are made-up test numbers.
"""
import argparse
import random
import sys
import time
from urllib.parse import urlparse

RISKY_ADDRESS = "near masjid wali gali"
GOOD_ADDRESS = "House 21, Street 6, Block B, Gulberg III, Lahore"


def _check(response, what):
    if response.status_code >= 400:
        raise SystemExit(f"{what} failed: HTTP {response.status_code} {response.text[:200]}")
    return response.json()


def _wait_for(client, order_ref, statuses, seconds=30):
    deadline = time.time() + seconds
    while time.time() < deadline:
        orders = _check(client.get("/api/seller/orders?view=all"), "list orders")["orders"]
        order = next((o for o in orders if o["ref"] == order_ref), None)
        if order and order["status"] in statuses:
            return order
        time.sleep(0.5)
    raise SystemExit(f"order {order_ref} did not reach {statuses} in {seconds}s (is the worker running?)")


def run(client, customer_client=None, say=print, drain=None):
    """drain: optional callable that processes queued events (tests run without a worker)."""
    customer = customer_client or client
    started = time.time()
    suffix = random.randint(1000000, 9999999)
    phone = f"0300{suffix}"

    def step(text):
        say(f"[{time.time() - started:5.1f}s] {text}")

    _check(client.post("/api/seller/signup", json={"shop_name": f"Demo Shop {suffix}", "phone": phone,
                                                   "pin": "2580", "language": "roman"}), "sign-up")
    me = _check(client.get("/api/seller/me"), "profile")
    step(f"1. Signed up as '{me['shop_name']}'. Shop link: {me['links']['shop']}")

    rows = _check(client.post("/api/seller/products/parse", json={
        "text": "Lawn suit 3 piece - Rs 2500 - 10 pcs\nKhussa - 1800 - 4"}), "read product list")["rows"]
    _check(client.post("/api/seller/products", json={"products": [
        {"name": r["name"], "price": r["price"], "stock": r["stock"]} for r in rows]}), "save products")
    products = _check(client.get("/api/seller/products"), "products")["products"]
    step(f"2. Added {len(products)} products from a typed list: " + ", ".join(p["name"] for p in products))

    slug = me["slug"]
    items = [{"product_id": products[0]["id"], "qty": 1}]
    quote = _check(customer.post(f"/api/shop/{slug}/quote", json={"items": items}), "quote")
    placed = _check(customer.post(f"/api/shop/{slug}/order", json={
        "items": items, "customer_name": "Test Customer", "phone": f"0321{random.randint(1000000, 9999999)}",
        "address": RISKY_ADDRESS, "expected_total": quote["total"]}), "place order")
    step(f"3. Customer ordered on the shop link: #{placed['ref']} Rs {placed['total']} (vague address)")

    if drain:
        drain()
    order = _wait_for(client, placed["ref"], ("awaiting_confirmation", "cleared", "needs_human"))
    step(f"4. Scored {order['risk_level']} risk -> {order['status']}. Reasons: {'; '.join(order['reasons'])}")

    if order["status"] != "cleared":
        sent = _check(client.post(f"/api/seller/orders/{order['id']}/send-link", json={}), "send link")
        # Show only that it opens WhatsApp: the made-up number could still belong to someone.
        step(f"5. Seller taps 'WhatsApp par tasdeeq bhejein' (opens {sent['whatsapp_url'].split('/')[2]} with the message)")
        token = sent["url"].rsplit("/", 1)[1]
        _check(customer.get(f"/api/confirm/{token}"), "open link")
        _check(customer.post(f"/api/confirm/{token}", json={"answer": "change_address",
                                                            "new_address": GOOD_ADDRESS}), "answer link")
        step("6. Customer opened the link and corrected the address")
        if drain:
            drain()
        order = _wait_for(client, placed["ref"], ("confirmed",))
        step(f"7. Order is {order['status']}; address now: {order['address']}")

    usage = _check(client.post(f"/api/seller/orders/{order['id']}/ship",
                               json={"courier_name": "Leopards", "tracking_no": "DEMO-001"}), "ship")["usage"]
    step(f"8. Shipped. This month: {usage['shipped']} shipped, {usage['free_left']} free left, bill Rs {usage['bill_rs']}")

    _check(client.post(f"/api/seller/orders/{order['id']}/outcome", json={"outcome": "delivered"}), "outcome")
    results = _check(client.get("/api/seller/results"), "results")
    step(f"9. Delivered. Results: {results['orders']} order, {results['delivered']} delivered, "
         f"return rate {results['return_rate_pct']}%, sign-up to first order {results['minutes_to_first_order']} min")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--allow-remote", action="store_true")
    args = parser.parse_args()
    host = urlparse(args.base).hostname
    if host not in ("127.0.0.1", "localhost", "::1") and not args.allow_remote:
        sys.exit("Refusing to fill a non-local server with demo shops. Use --allow-remote on purpose.")
    import httpx
    with httpx.Client(base_url=args.base, timeout=20, trust_env=False) as seller, \
            httpx.Client(base_url=args.base, timeout=20, trust_env=False) as customer:
        run(seller, customer)
    print("Demo finished.")


if __name__ == "__main__":
    main()
