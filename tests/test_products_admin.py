"""Products, photos, AI chat inbox and the admin view, on a real PostgreSQL (PGlite)."""
from unittest.mock import patch

from fastapi.testclient import TestClient

import deps
from tests.pgtest import DbTestCase

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


class ProductsAndAdminTests(DbTestCase):
    def setUp(self):
        super().setUp()
        import web_gateway
        deps.reset_rate_limits()
        self.client = TestClient(web_gateway.app)
        r = self.client.post("/api/seller/signup", json={"shop_name": "Noor Crafts", "phone": "03001112233",
                                                         "pin": "9090"})
        self.assertEqual(r.status_code, 200, r.text)

    def tearDown(self):
        self.client.close()
        super().tearDown()

    def test_product_edit_hide_and_photo(self):
        pid = self.client.post("/api/seller/products", json={"products": [
            {"name": "Clay pot", "price": 650, "stock": 3}]}).json()["ids"][0]
        up = self.client.post("/api/seller/products/images", content=PNG, headers={"Content-Type": "image/png"})
        self.assertEqual(up.status_code, 200, up.text)
        url = up.json()["url"]
        self.assertRegex(url, r"^/img/[a-f0-9]{32}$")
        fake = self.client.post("/api/seller/products/images", content=b"not an image",
                                headers={"Content-Type": "image/png"})
        self.assertEqual(fake.status_code, 415)
        r = self.client.put(f"/api/seller/products/{pid}", json={"price": 700, "image_urls": [url]})
        self.assertEqual(r.status_code, 200, r.text)
        bad = self.client.put(f"/api/seller/products/{pid}", json={"image_urls": ["javascript:alert(1)"]})
        self.assertEqual(bad.status_code, 422)
        img = self.client.get(url)
        self.assertEqual((img.status_code, img.headers["content-type"], img.content), (200, "image/png", PNG))

        shop = self.client.get("/api/shop/noor-crafts").json()
        self.assertEqual((shop["products"][0]["price"], shop["products"][0]["image"]), ("700.00", url))
        self.client.put(f"/api/seller/products/{pid}", json={"active": False})
        self.assertEqual(self.client.get("/api/shop/noor-crafts").json()["products"], [])
        self.assertEqual(len(self.client.get("/api/seller/products").json()["products"]), 1)

    def test_ai_import_needs_the_ai_switched_on(self):
        r = self.client.post("/api/seller/products/parse-file", content=PNG, headers={"Content-Type": "image/png"})
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()["detail"], "ai_off")
        csv_rows = self.client.post("/api/seller/products/parse-file", content=b"Name,Price,Stock\nMug,450,12",
                                    headers={"Content-Type": "text/csv"}).json()["rows"]
        self.assertEqual((csv_rows[0]["name"], csv_rows[0]["price"], csv_rows[0]["stock"]), ("Mug", 450, 12))

    def test_settings_are_validated(self):
        ok = self.client.put("/api/seller/settings", json={"language": "ur", "confirm_method": "none",
                                                           "baseline_return_pct": 22.5, "return_cost_rs": 380})
        self.assertEqual(ok.status_code, 200)
        me = self.client.get("/api/seller/me").json()
        self.assertEqual((me["language"], me["confirm_method"], me["baseline_return_pct"], me["return_cost_rs"]),
                         ("ur", "none", 22.5, 380))
        self.assertEqual(self.client.put("/api/seller/settings", json={"courier": "dhl"}).status_code, 422)
        no_account = self.client.put("/api/seller/settings", json={"courier": "tcs"})
        self.assertEqual((no_account.status_code, no_account.json()["detail"]), (409, "courier_account_missing"))
        self.assertEqual(self.client.put("/api/seller/settings", json={"baseline_return_pct": 140}).status_code, 422)

    def test_ai_chat_handoff_reaches_the_sellers_inbox_only(self):
        seller_id = self.q1("select id from sellers")[0]
        r = self.client.post("/api/chat/start", json={"phone": "0321 4445566", "name": "Sana", "shop": "noor-crafts"})
        conv = r.json()["conversation_id"]
        self.q("update conversations set handoff_mode='pending', handoff_reason='Size question', "
               "handoff_requested_at=now() where id=%s", (conv,))
        inbox = self.client.get("/api/seller/inbox").json()["conversations"]
        self.assertEqual([(c["id"], c["reason"]) for c in inbox], [(conv, "Size question")])
        self.assertEqual(self.client.post(f"/api/seller/inbox/{conv}/reply", json={"text": "hi"}).status_code, 409)
        self.assertEqual(self.client.post(f"/api/seller/inbox/{conv}/takeover").json()["mode"], "human")
        self.assertEqual(self.client.post(f"/api/seller/inbox/{conv}/reply", json={"text": "Size M hai"}).status_code, 200)
        msgs = self.client.get(f"/api/seller/inbox/{conv}").json()["messages"]
        self.assertEqual(msgs[-1]["body"], "Size M hai")
        self.assertEqual(self.client.post(f"/api/seller/inbox/{conv}/resume").json()["mode"], "ai")
        import web_gateway
        with TestClient(web_gateway.app) as other:
            other.post("/api/seller/signup", json={"shop_name": "Other", "phone": "03009998877", "pin": "1111"})
            self.assertEqual(other.get(f"/api/seller/inbox/{conv}").status_code, 404)
        self.assertIsNotNone(seller_id)

    def test_admin_view_needs_the_token_and_shows_no_customer_data(self):
        pid = self.client.post("/api/seller/products", json={"products": [
            {"name": "Clay pot", "price": 650, "stock": 3}]}).json()["ids"][0]
        self.client.post("/api/shop/noor-crafts/order", json={
            "items": [{"product_id": pid, "qty": 1}], "customer_name": "Secret Customer", "phone": "0321 7778899",
            "address": "House 9, Street 1, F-7, Islamabad", "expected_total": "650.00"})
        self.assertEqual(self.client.get("/api/admin/overview").status_code, 401)
        self.assertEqual(self.client.get("/api/admin/overview", headers={"X-Admin-Token": "wrong"}).status_code, 401)
        r = self.client.get("/api/admin/overview", headers={"X-Admin-Token": "test-admin-token"})
        self.assertEqual(r.status_code, 200)
        body = r.text
        for secret in ("Secret Customer", "7778899", "F-7", "Islamabad"):
            self.assertNotIn(secret, body)
        data = r.json()
        self.assertEqual((data["totals"]["sellers"], data["totals"]["orders"]), (1, 1))
        self.assertEqual(data["sellers"][0]["shop"], "Noor Crafts")

    def test_health_check(self):
        r = self.client.get("/healthz")
        data = r.json()
        self.assertEqual((data["ok"], data["database"]), (True, "ok"))
        self.assertIsInstance(data["db_ms"], float)


class MigrateTests(DbTestCase):
    def test_migrate_builds_an_empty_database_and_is_repeatable(self):
        import migrate
        self.q("drop schema public cascade; create schema public; drop extension if exists vector")
        self.q("drop type if exists order_status, risk_level cascade")
        with patch("migrate.connect", lambda: self.conn):
            self.assertEqual(migrate.main(), 0)
            self.assertEqual(migrate.main(), 0)  # second run applies nothing
        names = [r[0] for r in self.q("select filename from schema_migrations order by 1")]
        self.assertEqual(names[0], "002_call_sessions.sql")
        self.assertIn("008_seller_app.sql", names)
        self.assertIsNotNone(self.q1("select to_regclass('public.billing_events')")[0])
