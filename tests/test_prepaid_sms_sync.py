"""Prepaid links for high-risk orders, SMS tracking links, CSV and Google Sheets sync."""
import json
import os
import re
import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from urllib.parse import parse_qs

from fastapi.testclient import TestClient

import deps
import replay
import sheets
import sms
from tests.pgtest import DbTestCase

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
RISKY = "near the big mosque"
GOOD = "House 12, Street 4, Block C, Gulberg III, Lahore"
DAY = datetime(2026, 11, 29, 6, 0, tzinfo=timezone.utc)      # 11:00 in Pakistan
NIGHT = datetime(2026, 11, 29, 18, 0, tzinfo=timezone.utc)   # 23:00 in Pakistan


class Base(DbTestCase):
    def setUp(self):
        super().setUp()
        replay.reset()
        import web_gateway
        deps.reset_rate_limits()
        self.env = patch.dict(os.environ, {"CALL_PROVIDER": "", "COURIER_PROVIDER": "sandbox"})
        self.env.start()
        self.client = TestClient(web_gateway.app)
        self.client.post("/api/seller/signup", json={"shop_name": "Ali Fashion", "phone": "0300 1234567", "pin": "4821"})
        self.client.post("/api/seller/products", json={"products": [{"name": "Lawn suit", "price": 2500, "stock": 10},
                                                                    {"name": "Khussa", "price": 1800, "stock": 5}]})
        self.products = {p["name"]: p["id"] for p in self.client.get("/api/seller/products").json()["products"]}

    def tearDown(self):
        self.client.close()
        self.env.stop()
        super().tearDown()

    def order(self, address=GOOD, phone="0321 7654321"):
        items = [{"product_id": self.products["Lawn suit"], "qty": 1}]
        quote = self.client.post("/api/shop/ali-fashion/quote", json={"items": items}).json()
        r = self.client.post("/api/shop/ali-fashion/order", json={"items": items, "customer_name": "Ayesha",
                                                                  "phone": phone, "address": address,
                                                                  "expected_total": quote["total"]})
        self.drain()
        ref = r.json()["ref"]
        return next(o for o in self.client.get("/api/seller/orders?view=all").json()["orders"] if o["ref"] == ref)

    def high_risk_link(self):
        o = self.order(RISKY)
        self.q("update orders set risk_level='high' where id=%s", (o["id"],))
        self.assertEqual(o["status"], "awaiting_confirmation")
        token = self.client.post(f"/api/seller/orders/{o['id']}/send-link").json()["url"].rsplit("/", 1)[1]
        return o, token


class PrepaidTests(Base):
    def test_manual_prepaid_checked_by_seller_ships_with_nothing_to_collect(self):
        bad = self.client.put("/api/seller/connections/prepaid", json={"provider": "manual", "instructions": "hi"})
        self.assertEqual(bad.status_code, 422)
        self.client.put("/api/seller/connections/prepaid", json={
            "provider": "manual", "instructions": "JazzCash 0300 1112223, title Ali Fashion"})
        o, token = self.high_risk_link()
        info = self.client.get(f"/api/confirm/{token}").json()
        self.assertEqual((info["prepaid"]["method"], info["prepaid"]["amount"]), ("manual", "2500.00"))
        self.assertIn("0300 1112223", info["prepaid"]["instructions"])
        r = self.client.post(f"/api/confirm/{token}/prepaid/manual?reference=TX998877", content=PNG,
                             headers={"Content-Type": "image/png"})
        self.assertEqual(r.status_code, 200, r.text)
        detail = self.client.get(f"/api/seller/orders/{o['id']}").json()
        self.assertEqual((detail["prepaid"]["status"], detail["prepaid"]["reference"]), ("submitted", "TX998877"))
        self.assertEqual(self.client.get(f"/api/seller/orders/{o['id']}/prepaid/proof").content, PNG)
        ok = self.client.post(f"/api/seller/orders/{o['id']}/prepaid", json={"decision": "received"})
        self.assertEqual(ok.json()["payment"], "paid")
        detail = self.client.get(f"/api/seller/orders/{o['id']}").json()
        self.assertEqual((detail["status"], detail["payment_mode"]), ("confirmed", "prepaid"))
        self.client.post(f"/api/seller/orders/{o['id']}/ship", json={})
        self.assertEqual(float(self.q1("select cod_amount from deliveries")[0]), 0.0)   # nothing to collect
        self.client.post(f"/api/seller/orders/{o['id']}/outcome", json={"outcome": "delivered"})
        stats = self.client.get("/api/seller/results").json()["prepaid"]
        self.assertEqual((stats["offered"], stats["paid"], stats["conversion_pct"]), (1, 1, 100.0))
        self.assertEqual(stats["prepaid"], {"completed": 1, "return_rate_pct": 0.0})

    def test_test_payment_confirms_but_courier_still_collects_cash(self):
        self.client.put("/api/seller/connections/prepaid", json={"provider": "jazzcash", "mode": "fake"})
        o, token = self.high_risk_link()
        self.assertTrue(self.client.get(f"/api/confirm/{token}").json()["prepaid"]["test"])
        start = self.client.post(f"/api/confirm/{token}/prepaid/start").json()
        page = self.client.post("/pay/fake/jazzcash", data=start["fields"])
        action, inputs = re.findall(r'<form method="post" action="([^"]+)">(.*?)</form>', page.text, re.S)[0]
        fields = dict(re.findall(r'name="([^"]+)" value="([^"]*)"', inputs))
        back = self.client.post(action.replace("http://testserver", ""), data=fields, follow_redirects=False)
        self.assertEqual(back.headers["location"], "/paid?k=order&r=paid")
        detail = self.client.get(f"/api/seller/orders/{o['id']}").json()
        self.assertEqual((detail["status"], detail["payment_mode"], detail["prepaid"]["test"]), ("confirmed", "cod", True))
        self.client.post(f"/api/seller/orders/{o['id']}/ship", json={})
        self.assertEqual(float(self.q1("select cod_amount from deliveries")[0]), 2500.0)

    def test_not_offered_for_medium_risk_or_without_settings(self):
        o = self.order(RISKY)
        token = self.client.post(f"/api/seller/orders/{o['id']}/send-link").json()["url"].rsplit("/", 1)[1]
        self.assertIsNone(self.client.get(f"/api/confirm/{token}").json()["prepaid"])     # no settings
        self.client.put("/api/seller/connections/prepaid", json={"provider": "manual", "instructions": "Easypaisa 0300 1"})
        self.assertIsNone(self.client.get(f"/api/confirm/{token}").json()["prepaid"])     # not high risk
        r = self.client.post(f"/api/confirm/{token}/prepaid/manual?reference=TX998877", content=PNG,
                             headers={"Content-Type": "image/png"})
        self.assertEqual(r.json()["detail"]["code"], "not_offered")


class SmsTests(Base):
    def shipped(self):
        self.client.put("/api/seller/connections/sms", json={"enabled": True})
        o = self.order()
        self.client.post(f"/api/seller/orders/{o['id']}/ship", json={})
        return o

    def test_tracking_sms_in_daytime_with_the_template_variables(self):
        o = self.shipped()
        self.assertEqual(self.q1("select status from sms_messages")[0], "queued")
        self.assertEqual(sms.send_due(self.conn, now=NIGHT), 0)                 # not at night
        sent = []
        self.assertEqual(sms.send_due(self.conn, now=DAY, transport=replay.transport("sendpk", digits=6, record=sent)), 1)
        form = parse_qs(sent[0].content.decode())
        self.assertEqual(form["mobile"], ["923217654321"])
        variables = json.loads(form["message"][0])
        self.assertEqual(variables["shop"], "Ali Fashion")
        token = variables["link"].rsplit("/", 1)[1]
        self.assertEqual(self.q1("select status, provider_ref is not null from sms_messages"), ("sent", True))
        # The tracking page shows the parcel but not the phone or address.
        page = self.client.get(f"/api/track/{token}")
        self.assertEqual((page.json()["status"], page.json()["ref"]), ("dispatched", o["ref"]))
        self.assertNotIn("7654321", page.text)
        self.assertNotIn("Gulberg", page.text)
        self.assertEqual(sms.send_due(self.conn, now=DAY), 0)                   # once per order

    def test_customer_can_opt_out_and_failures_stop_after_three(self):
        o = self.shipped()
        token = self.client.get(f"/api/seller/orders/{o['id']}").json()  # noqa: F841 (order exists)
        tok = self.q1("select track_token_hash from deliveries")[0]
        self.assertTrue(tok)
        import orders_service as osvc
        self.client.post(f"/api/track/{osvc.track_token(o['id'])}/no-sms")
        self.assertEqual(self.q1("select status from sms_messages")[0], "skipped")

        o2 = self.order(phone="0333 1112223")
        self.client.post(f"/api/seller/orders/{o2['id']}/ship", json={})
        no_credit = json.loads((replay.ROOT / "sendpk" / "errors" / "no_credit.json").read_text())
        broken = replay.transport("sendpk", overrides={"send": no_credit})
        for _ in range(3):
            sms.send_due(self.conn, now=DAY, transport=broken)
        self.assertEqual(self.q1("select status, attempts from sms_messages where order_id=%s", (o2["id"],)), ("failed", 3))

    def test_off_by_default_and_live_needs_keys(self):
        o = self.order()
        self.client.post(f"/api/seller/orders/{o['id']}/ship", json={})
        self.assertEqual(self.q1("select count(*) from sms_messages")[0], 0)
        with patch.dict(os.environ, {"SMS_MODE": "live"}):
            with self.assertRaises(sms.SmsError):
                sms.provider()


class SyncTests(Base):
    def test_csv_export_guards_formulas_and_import_previews_then_applies(self):
        self.client.post("/api/seller/products", json={"products": [{"name": "=HYPERLINK(\"x\")", "price": 10, "stock": 1}]})
        text = self.client.get("/api/seller/export/products.csv").text
        self.assertIn("'=HYPERLINK", text)
        lawn = self.products["Lawn suit"]
        csv_text = f"id,name,price,stock,active\n{lawn},Lawn suit,2700,8,yes\n,Dupatta,900,3,yes\n,Broken,abc,1,yes\n"
        preview = self.client.post("/api/seller/import/products", content=csv_text, headers={"Content-Type": "text/csv"}).json()
        self.assertEqual((len(preview["plan"]["create"]), len(preview["plan"]["update"]), preview["applied"]), (1, 1, None))
        self.assertEqual(preview["plan"]["errors"][0]["error"], "bad_price")
        self.assertEqual(self.q1("select price from products where id=%s", (lawn,))[0], 2500)   # preview changed nothing
        done = self.client.post("/api/seller/import/products?apply=true", content=csv_text,
                                headers={"Content-Type": "text/csv"}).json()
        self.assertEqual(done["applied"], {"created": 1, "updated": 1})
        self.assertEqual(self.q1("select price, stock from products where id=%s", (lawn,)), (2700, 8))

    def test_csv_orders_new_rows_and_outcomes(self):
        o = self.order()
        self.client.post(f"/api/seller/orders/{o['id']}/ship", json={})
        exported = self.client.get("/api/seller/export/orders.csv").text
        self.assertIn(o["ref"], exported)
        csv_text = ("ref,customer,phone,address,items,tracking,outcome\n"
                    f"{o['ref']},,,,,TCS-123,delivered\n"
                    ",Sana Bibi,0333 4445566,House 5 Street 9 Model Town Lahore,2 x Khussa,,\n"
                    ",Bad Row,0333 4445566,House 5 Street 9 Model Town Lahore,1 x Unknown,,\n")
        r = self.client.post("/api/seller/import/orders?apply=true", content=csv_text, headers={"Content-Type": "text/csv"}).json()
        self.assertEqual((len(r["applied"]["created"]), r["applied"]["updated"]), (1, 1))
        self.assertEqual(r["applied"]["errors"][0]["error"], "unknown_items")
        self.assertEqual(self.q1("select status from orders where id=%s", (o["id"],))[0], "delivered")
        self.assertEqual(self.q1("select tracking_no from deliveries")[0], "TCS-123")
        self.assertEqual(self.q1("select total_amount, source from orders where source='sheet'"), (3600, "sheet"))  # DB prices

    def test_google_sheet_two_way_merge(self):
        sid = "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789"
        sheets._FAKE_BOOK.clear()
        self.assertEqual(self.client.put("/api/seller/connections/sheets", json={"url": "not a sheet"}).status_code, 422)
        self.client.put("/api/seller/connections/sheets", json={"url": f"https://docs.google.com/spreadsheets/d/{sid}/edit"})
        first = self.client.post("/api/seller/sync/sheets")
        self.assertEqual(first.status_code, 200, first.text)
        book = sheets._FAKE_BOOK[sid]
        self.assertEqual(book["Products"][0], ["id", "name", "name_ur", "price", "stock", "active"])
        lawn = self.products["Lawn suit"]
        row = next(r for r in book["Products"] if r[0] == lawn)
        row[3] = "2600.00"                                            # sheet: price edit
        self.q("update products set stock=9 where id=%s", (lawn,))     # app: stock edit
        book["Products"].append(["", "Dupatta", "", "900", "4", "yes"])   # sheet: new product
        khussa = next(r for r in book["Products"] if r[1] == "Khussa")
        khussa[3] = "1999.00"                                          # both sides edit the same cell
        self.q("update products set price=1700 where name='Khussa'")
        report = self.client.post("/api/seller/sync/sheets").json()
        self.assertEqual(self.q1("select price, stock from products where id=%s", (lawn,)), (2600, 9))
        self.assertEqual(self.q1("select price from products where name='Khussa'")[0], 1700)   # app wins a conflict
        self.assertEqual(report["conflicts"][0]["field"], "price")
        self.assertEqual(self.q1("select count(*) from products where name='Dupatta'")[0], 1)
        self.assertTrue(all(r[0] for r in book["Products"][1:]))        # every row now has an id

        o = self.order()
        self.client.post(f"/api/seller/orders/{o['id']}/ship", json={})
        self.client.post("/api/seller/sync/sheets")
        orders = book["Orders"]
        header = orders[0]
        line = next(r for r in orders[1:] if r[0] == o["ref"])
        line[header.index("tracking")] = "LE998877"
        self.client.post("/api/seller/sync/sheets")
        self.assertEqual(self.q1("select tracking_no from deliveries")[0], "LE998877")
        self.q("update deliveries set tracking_no='CHANGED-IN-APP'")
        self.client.post("/api/seller/sync/sheets")                    # the old sheet value is not re-applied
        self.assertEqual(self.q1("select tracking_no from deliveries")[0], "CHANGED-IN-APP")

    def test_service_account_jwt(self):
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding, rsa
        import base64
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption()).decode()
        token = sheets.make_jwt("bot@proj.iam.gserviceaccount.com", pem, now=1_800_000_000)
        head, body, sig = token.split(".")
        pad = lambda s: s + "=" * (-len(s) % 4)  # noqa: E731
        claims = json.loads(base64.urlsafe_b64decode(pad(body)))
        self.assertEqual(json.loads(base64.urlsafe_b64decode(pad(head))), {"alg": "RS256", "typ": "JWT"})
        self.assertEqual((claims["aud"], claims["exp"] - claims["iat"], claims["scope"]),
                         ("https://oauth2.googleapis.com/token", 3600, "https://www.googleapis.com/auth/spreadsheets"))
        key.public_key().verify(base64.urlsafe_b64decode(pad(sig)), f"{head}.{body}".encode(),
                                padding.PKCS1v15(), hashes.SHA256())


if __name__ == "__main__":
    unittest.main()
