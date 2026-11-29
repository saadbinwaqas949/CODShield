"""End to end on a real PostgreSQL (PGlite): a first-time seller from sign-up to a
delivered order, plus the guards around it (tenancy, PIN lockout, prices, stock)."""
import os
from unittest.mock import patch

from fastapi.testclient import TestClient

import deps
from tests.pgtest import DbTestCase

GOOD_ADDRESS = "House 12, Street 4, Block C, Johar Town, Lahore"
RISKY_ADDRESS = "near masjid wali gali"


class SellerFlowTests(DbTestCase):
    def setUp(self):
        super().setUp()
        import web_gateway
        deps.reset_rate_limits()
        # Use the seller's own confirmation setting (link), not the global fake caller.
        self.env = patch.dict(os.environ, {"CALL_PROVIDER": ""})
        self.env.start()
        self.client = TestClient(web_gateway.app)

    def tearDown(self):
        self.client.close()
        self.env.stop()
        super().tearDown()

    # ---------- helpers ----------
    def signup(self, client=None, phone="0300 1234567", shop="Ali Fashion"):
        client = client or self.client
        r = client.post("/api/seller/signup", json={"shop_name": shop, "phone": phone, "pin": "4821",
                                                    "language": "roman"})
        self.assertEqual(r.status_code, 200, r.text)
        return client.get("/api/seller/me").json()

    def add_products(self, client=None):
        client = client or self.client
        rows = client.post("/api/seller/products/parse", json={
            "text": "Lawn suit 3 piece - Rs 2500 - 10 pcs\nKhussa - 1800 - 4\nDupatta, 900, 2"}).json()["rows"]
        self.assertEqual([(r["name"], r["price"], r["stock"]) for r in rows],
                         [("Lawn suit 3 piece", 2500, 10), ("Khussa", 1800, 4), ("Dupatta", 900, 2)])
        r = client.post("/api/seller/products", json={"products": [
            {"name": r["name"], "price": r["price"], "stock": r["stock"]} for r in rows]})
        self.assertEqual(r.status_code, 200, r.text)
        return {p["name"]: p for p in client.get("/api/seller/products").json()["products"]}

    def shop_order(self, slug, items, address=GOOD_ADDRESS, phone="0321 7654321", name="Ayesha"):
        quote = self.client.post(f"/api/shop/{slug}/quote", json={"items": items})
        self.assertEqual(quote.status_code, 200, quote.text)
        r = self.client.post(f"/api/shop/{slug}/order", json={
            "items": items, "customer_name": name, "phone": phone, "address": address,
            "expected_total": quote.json()["total"]})
        return r

    def order_by_ref(self, ref):
        orders = self.client.get("/api/seller/orders?view=all").json()["orders"]
        return next(o for o in orders if o["ref"] == ref)

    # ---------- the happy path ----------
    def test_first_seller_from_signup_to_delivered_order(self):
        me = self.signup()
        self.assertTrue(me["links"]["shop"].endswith("/s/ali-fashion"))
        self.assertEqual(me["usage"], {"shipped": 0, "free_left": 30, "bill_rs": 0,
                                       "next_order_costs_rs": 0, "capped": False})
        products = self.add_products()
        lawn = products["Lawn suit 3 piece"]

        shop = self.client.get("/api/shop/ali-fashion").json()
        self.assertEqual(len(shop["products"]), 3)
        self.assertNotIn("stock", shop["products"][0])  # customers never see stock counts

        r = self.shop_order("ali-fashion", [{"product_id": lawn["id"], "qty": 2}])
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["total"], "5000.00")
        self.drain()
        order = self.order_by_ref(r.json()["ref"])
        self.assertEqual(order["source"], "shop_link")
        self.assertEqual(order["status"], "cleared", order)  # good address, low risk
        self.assertEqual(self.q1("select stock from products where id=%s", (lawn["id"],))[0], 8)

        ship = self.client.post(f"/api/seller/orders/{order['id']}/ship", json={})
        self.assertEqual(ship.json()["status"], "dispatched")
        self.assertEqual(ship.json()["usage"]["shipped"], 1)
        again = self.client.post(f"/api/seller/orders/{order['id']}/ship", json={})
        self.assertEqual(again.status_code, 409)
        self.assertEqual(self.q1("select count(*) from billing_events")[0], 1)

        done = self.client.post(f"/api/seller/orders/{order['id']}/outcome", json={"outcome": "delivered"})
        self.assertEqual(done.json()["status"], "delivered")
        results = self.client.get("/api/seller/results").json()
        self.assertEqual((results["orders"], results["delivered"], results["return_rate_pct"]), (1, 1, 0.0))
        self.assertIsNotNone(results["minutes_to_first_order"])
        self.assertIsNone(results["estimated_saved_rs"])  # no cost entered, so no savings claim

    def test_risky_order_is_confirmed_by_customer_link(self):
        self.signup()
        lawn = self.add_products()["Lawn suit 3 piece"]
        r = self.shop_order("ali-fashion", [{"product_id": lawn["id"], "qty": 1}], address=RISKY_ADDRESS)
        self.drain()
        order = self.order_by_ref(r.json()["ref"])
        self.assertEqual(order["status"], "awaiting_confirmation", order)
        self.assertEqual(order["confirm"]["provider"], "link")
        self.assertTrue(order["reasons"])

        sent = self.client.post(f"/api/seller/orders/{order['id']}/send-link").json()
        self.assertTrue(sent["whatsapp_url"].startswith("https://wa.me/923217654321?text="))
        self.assertIn(sent["url"], sent["message"])
        token = sent["url"].rsplit("/", 1)[1]
        # The link is stored only as a hash.
        self.assertIsNone(self.q1("select 1 from call_sessions where token_hash=%s", (token,)))

        info = self.client.get(f"/api/confirm/{token}").json()
        self.assertEqual((info["state"], info["total"], info["customer_name"]), ("open", "2500.00", "Ayesha"))
        self.assertNotIn("phone", info)
        answer = self.client.post(f"/api/confirm/{token}", json={"answer": "confirm", "no_calls": True})
        self.assertEqual(answer.status_code, 200, answer.text)
        self.drain()
        order = self.order_by_ref(order["ref"])
        self.assertEqual(order["status"], "confirmed")
        self.assertEqual(self.client.post(f"/api/confirm/{token}", json={"answer": "cancel"}).status_code, 409)
        self.assertTrue(self.q1("select no_calls from customers")[0])
        results = self.client.get("/api/seller/results").json()
        self.assertEqual(results["links"], {"sent": 1, "opened": 1, "answered": 1})

    def test_english_shop_gets_english_pages_and_whatsapp_message(self):
        r = self.client.post("/api/seller/signup", json={"shop_name": "Ali Fashion", "phone": "0300 1234567",
                                                         "pin": "4821", "language": "en"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.client.get("/api/seller/me").json()["language"], "en")
        lawn = self.add_products()["Lawn suit 3 piece"]
        self.assertEqual(self.client.get("/api/shop/ali-fashion").json()["language"], "en")
        r = self.shop_order("ali-fashion", [{"product_id": lawn["id"], "qty": 1}], address=RISKY_ADDRESS)
        self.drain()
        order = self.order_by_ref(r.json()["ref"])
        sent = self.client.post(f"/api/seller/orders/{order['id']}/send-link").json()
        self.assertTrue(sent["message"].startswith(
            "Hello Ayesha! Your order from Ali Fashion: 1 x Lawn suit 3 piece. Total Rs 2,500"), sent["message"])
        token = sent["url"].rsplit("/", 1)[1]
        self.assertEqual(self.client.get(f"/api/confirm/{token}").json()["language"], "en")
        # The seller can switch language later; an unknown language is refused.
        self.assertEqual(self.client.put("/api/seller/settings", json={"language": "ur"}).status_code, 200)
        self.assertEqual(self.client.get("/api/seller/me").json()["language"], "ur")
        self.assertEqual(self.client.put("/api/seller/settings", json={"language": "fr"}).status_code, 422)

    def test_customer_cancel_by_link_restores_stock_and_counts_as_saved(self):
        self.signup()
        self.client.put("/api/seller/settings", json={"return_cost_rs": 450, "baseline_return_pct": 30})
        khussa = self.add_products()["Khussa"]
        r = self.shop_order("ali-fashion", [{"product_id": khussa["id"], "qty": 3}], address=RISKY_ADDRESS)
        self.drain()
        order = self.order_by_ref(r.json()["ref"])
        token = self.client.post(f"/api/seller/orders/{order['id']}/send-link").json()["url"].rsplit("/", 1)[1]
        self.client.post(f"/api/confirm/{token}", json={"answer": "cancel"})
        self.drain()
        self.assertEqual(self.order_by_ref(order["ref"])["status"], "cancelled")
        self.assertEqual(self.q1("select stock from products where id=%s", (khussa["id"],))[0], 4)
        results = self.client.get("/api/seller/results").json()
        self.assertEqual(results["cancelled_by_customer_before_shipping"], 1)
        self.assertEqual(results["estimated_saved_rs"], 450)
        self.assertEqual(results["baseline_return_pct"], 30.0)

    def test_seller_can_confirm_or_cancel_and_link_stops_working(self):
        self.signup()
        lawn = self.add_products()["Lawn suit 3 piece"]
        r = self.shop_order("ali-fashion", [{"product_id": lawn["id"], "qty": 1}], address=RISKY_ADDRESS)
        self.drain()
        order = self.order_by_ref(r.json()["ref"])
        token = self.client.post(f"/api/seller/orders/{order['id']}/send-link").json()["url"].rsplit("/", 1)[1]
        d = self.client.post(f"/api/seller/orders/{order['id']}/decision", json={"decision": "confirm"})
        self.assertEqual(d.json()["status"], "confirmed")
        self.assertEqual(self.client.get(f"/api/confirm/{token}").json()["state"], "closed")
        c = self.client.post(f"/api/seller/orders/{order['id']}/decision", json={"decision": "cancel"})
        self.assertEqual(c.json()["status"], "cancelled")  # confirmed -> cancelled is allowed
        self.assertEqual(self.q1("select stock from products where id=%s", (lawn["id"],))[0], 10)
        self.assertEqual(self.client.post(f"/api/seller/orders/{order['id']}/ship", json={}).status_code, 409)

    def test_ship_all_ready_and_manual_courier_details(self):
        self.signup()
        lawn = self.add_products()["Lawn suit 3 piece"]
        for phone in ("0300 1111111", "0300 2222222"):
            self.shop_order("ali-fashion", [{"product_id": lawn["id"], "qty": 1}], phone=phone)
        self.drain()
        with patch.dict(os.environ, {"COURIER_PROVIDER": ""}):
            one = self.client.get("/api/seller/orders?view=todo").json()["orders"][0]
            self.client.post(f"/api/seller/orders/{one['id']}/ship",
                             json={"courier_name": "Leopards", "tracking_no": "LP123"})
            r = self.client.post("/api/seller/orders/ship-ready").json()
        self.assertEqual(r["shipped"], 1)
        self.assertEqual(r["usage"]["shipped"], 2)
        rows = self.q("select courier,tracking_no,mode from deliveries order by courier")
        self.assertEqual(rows, [("Apna courier", None, "manual"), ("Leopards", "LP123", "manual")])

    # ---------- guards ----------
    def test_sellers_cannot_see_or_touch_each_others_orders(self):
        self.signup()
        lawn = self.add_products()["Lawn suit 3 piece"]
        r = self.shop_order("ali-fashion", [{"product_id": lawn["id"], "qty": 1}])
        self.drain()
        order = self.order_by_ref(r.json()["ref"])
        import web_gateway
        with TestClient(web_gateway.app) as other:
            self.signup(other, phone="0333 9999999", shop="Sara Store")
            self.assertEqual(other.get("/api/seller/orders?view=all").json()["orders"], [])
            self.assertEqual(other.get(f"/api/seller/orders/{order['id']}").status_code, 404)
            self.assertEqual(other.post(f"/api/seller/orders/{order['id']}/ship", json={}).status_code, 404)
            self.assertEqual(other.put(f"/api/seller/products/{lawn['id']}", json={"price": 1}).status_code, 404)
            # A seller cannot order another seller's product through their own shop link.
            self.assertEqual(self.client.post("/api/shop/sara-store/quote", json={
                "items": [{"product_id": lawn["id"], "qty": 1}]}).status_code, 422)
        self.assertEqual(self.client.get("/api/seller/orders/" + order["id"]).status_code, 200)

    def test_signed_out_requests_are_refused(self):
        self.assertEqual(self.client.get("/api/seller/me").status_code, 401)
        self.assertEqual(self.client.get("/api/seller/orders").status_code, 401)

    def test_wrong_pin_locks_after_five_tries(self):
        self.signup()
        self.client.post("/api/seller/logout")
        self.assertEqual(self.client.get("/api/seller/me").status_code, 401)
        codes = [self.client.post("/api/seller/login", json={"phone": "03001234567", "pin": "0000"}).status_code
                 for _ in range(5)]
        self.assertEqual(codes, [401] * 5)
        locked = self.client.post("/api/seller/login", json={"phone": "03001234567", "pin": "4821"})
        self.assertEqual(locked.status_code, 423)
        self.q("update sellers set locked_until=now() - interval '1 minute'")
        ok = self.client.post("/api/seller/login", json={"phone": "+92 300 1234567", "pin": "4821"})
        self.assertEqual(ok.status_code, 200)
        pin_hash = self.q1("select pin_hash from sellers")[0]
        self.assertTrue(pin_hash.startswith("scrypt$") and "4821" not in pin_hash)

    def test_duplicate_phone_and_bad_pin_are_rejected(self):
        self.signup()
        import web_gateway
        with TestClient(web_gateway.app) as other:
            r = other.post("/api/seller/signup", json={"shop_name": "X", "phone": "03001234567", "pin": "1234"})
            self.assertEqual(r.status_code, 422)  # shop name too short
            r = other.post("/api/seller/signup", json={"shop_name": "Xyz", "phone": "03001234567", "pin": "1234"})
            self.assertEqual(r.status_code, 409)
            r = other.post("/api/seller/signup", json={"shop_name": "Xyz", "phone": "03007777777", "pin": "12a4"})
            self.assertEqual(r.status_code, 422)

    def test_price_change_after_quote_needs_a_new_readback(self):
        self.signup()
        lawn = self.add_products()["Lawn suit 3 piece"]
        items = [{"product_id": lawn["id"], "qty": 1}]
        quote = self.client.post("/api/shop/ali-fashion/quote", json={"items": items}).json()
        self.client.put(f"/api/seller/products/{lawn['id']}", json={"price": 2700})
        r = self.client.post("/api/shop/ali-fashion/order", json={
            "items": items, "customer_name": "A", "phone": "03211234567", "address": GOOD_ADDRESS,
            "expected_total": quote["total"]})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["detail"]["quote"]["total"], "2700.00")
        self.assertEqual(self.q1("select count(*) from orders")[0], 0)

    def test_short_stock_and_customer_price_cannot_create_an_order(self):
        self.signup()
        dupatta = self.add_products()["Dupatta"]
        r = self.client.post("/api/shop/ali-fashion/quote", json={"items": [{"product_id": dupatta["id"], "qty": 3}]})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["detail"]["code"], "out_of_stock")
        r = self.client.post("/api/shop/ali-fashion/order", json={
            "items": [{"product_id": dupatta["id"], "qty": 1}], "customer_name": "A", "phone": "03211234567",
            "address": GOOD_ADDRESS, "expected_total": "1"})
        self.assertEqual(r.status_code, 409)  # the customer's price is never used
        self.assertEqual(self.q1("select count(*) from orders")[0], 0)

    def test_shop_order_validates_phone_and_honeypot(self):
        self.signup()
        lawn = self.add_products()["Lawn suit 3 piece"]
        base = {"items": [{"product_id": lawn["id"], "qty": 1}], "customer_name": "A",
                "address": GOOD_ADDRESS, "expected_total": "2500.00"}
        bad_phone = self.client.post("/api/shop/ali-fashion/order", json={**base, "phone": "+1 415 555 0100"})
        self.assertEqual(bad_phone.json()["detail"]["code"], "phone_invalid")
        bot = self.client.post("/api/shop/ali-fashion/order", json={**base, "phone": "03211234567",
                                                                    "website": "http://spam"})
        self.assertEqual(bot.status_code, 422)
        self.assertEqual(self.q1("select count(*) from orders")[0], 0)

    # ---------- pasted chat and manual orders ----------
    def test_pasted_whatsapp_chat_becomes_an_order_draft(self):
        self.signup()
        products = self.add_products()
        chat = ("[12/11/26, 9:41 PM] Customer: Assalam o alaikum, 2 khussa chahiye\n"
                "[12/11/26, 9:42 PM] Ali Fashion: Ji, naam aur address?\n"
                "[12/11/26, 9:43 PM] Customer: Naam: Bilal Ahmed\n"
                "[12/11/26, 9:43 PM] Customer: House 7, Street 9, Model Town, Lahore\n"
                "[12/11/26, 9:44 PM] Customer: 0345-1234567")
        draft = self.client.post("/api/seller/orders/parse-chat", json={"text": chat}).json()
        self.assertEqual(draft["customer_name"], "Bilal Ahmed")
        self.assertEqual(draft["phone"], "+923451234567")
        self.assertEqual(draft["address"], "House 7, Street 9, Model Town, Lahore")
        self.assertEqual(draft["items"], [{"product_id": products["Khussa"]["id"], "qty": 2}])
        self.assertEqual(draft["missing"], [])
        r = self.client.post("/api/seller/orders", json={
            "customer_name": draft["customer_name"], "phone": draft["phone"], "address": draft["address"],
            "items": draft["items"], "source": "paste"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["total"], "3600.00")
        self.drain()
        self.assertEqual(self.q1("select source,status::text from orders"), ("paste", "cleared"))

    def test_phones_are_encrypted_and_hashed_never_plain(self):
        self.signup()
        lawn = self.add_products()["Lawn suit 3 piece"]
        self.shop_order("ali-fashion", [{"product_id": lawn["id"], "qty": 1}], phone="0321 7654321")
        for table in ("customers", "sellers"):
            for row in self.q(f"select * from {table}"):
                self.assertFalse(any("7654321" in str(v) or "1234567" in str(v) for v in row), table)
        order = self.client.get("/api/seller/orders?view=all").json()["orders"][0]
        detail = self.client.get(f"/api/seller/orders/{order['id']}").json()
        self.assertEqual(detail["phone"], "+923217654321")  # shown to the order's own seller only

    def test_api_courier_without_an_account_refuses_and_nothing_ships(self):
        self.signup()
        lawn = self.add_products()["Lawn suit 3 piece"]
        r = self.shop_order("ali-fashion", [{"product_id": lawn["id"], "qty": 1}])
        self.drain()
        order = self.order_by_ref(r.json()["ref"])
        self.q("update sellers set courier='postex'")
        with patch.dict(os.environ, {"COURIER_PROVIDER": ""}):
            ship = self.client.post(f"/api/seller/orders/{order['id']}/ship", json={})
        self.assertEqual(ship.status_code, 502)
        self.assertEqual(ship.json()["detail"]["code"], "courier_failed")
        self.assertEqual(self.order_by_ref(order["ref"])["status"], "cleared")
        self.assertEqual(self.q1("select count(*) from billing_events")[0], 0)
        self.assertIn("PostEx account", ship.json()["detail"]["reason"])
        self.assertEqual(self.client.put("/api/seller/settings", json={"courier": "postex"}).status_code, 409)


class DemoScriptTests(DbTestCase):
    def test_demo_script_runs_from_signup_to_delivered(self):
        import web_gateway
        from scripts import demo
        deps.reset_rate_limits()
        lines = []
        with patch.dict(os.environ, {"CALL_PROVIDER": ""}), TestClient(web_gateway.app) as seller, \
                TestClient(web_gateway.app) as customer:
            results = demo.run(seller, customer, say=lines.append, drain=self.drain)
        self.assertEqual((results["orders"], results["delivered"]), (1, 1))
        self.assertEqual(len(lines), 9)
