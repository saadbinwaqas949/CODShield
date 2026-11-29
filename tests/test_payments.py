"""Bill payments: manual screenshot flow, JazzCash and Safepay hosted checkout (fake
mode: our stand-in pages and recorded replies), owner review, webhooks."""
import hashlib
import hmac
import json
import os
import re
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import deps
import payments
from payments.jazzcash import JazzCash, secure_hash
from payments.safepay import Safepay, webhook_signature_ok
from tests.pgtest import DbTestCase

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
ADMIN = {"X-Admin-Token": "test-admin-token"}


class AdapterTests(unittest.TestCase):
    def test_jazzcash_hash_and_return_checks(self):
        jc = JazzCash("fake", {})
        start = jc.start("T1", 150, "Bill", "http://testserver/pay/return/jazzcash/bill/1")
        f = start.fields
        self.assertEqual((f["pp_Amount"], f["pp_TxnCurrency"], f["pp_Version"]), ("15000", "PKR", "1.1"))
        # The hash covers sorted non-empty pp_/ppmpf_ values after the salt, HMAC-SHA256 with the salt.
        keys = sorted(k for k in f if k != "pp_SecureHash" and f[k] != "")
        message = "&".join(["fake-integrity-salt"] + [f[k] for k in keys])
        self.assertEqual(f["pp_SecureHash"], hmac.new(b"fake-integrity-salt", message.encode(), hashlib.sha256).hexdigest().upper())
        paid = jc.fake_reply(f, True)
        self.assertEqual(jc.verify_return(paid, "T1", 150).status, "paid")
        self.assertEqual(jc.verify_return({**paid, "pp_SecureHash": paid["pp_SecureHash"].lower()}, "T1", 150).status, "paid")
        self.assertEqual(jc.verify_return(paid, "T1", 999).status, "failed")              # amount
        self.assertEqual(jc.verify_return(paid, "T2", 150).status, "failed")              # reference
        forged = {**paid, "pp_ResponseCode": "000", "pp_Amount": "100"}
        forged["pp_SecureHash"] = secure_hash(forged, "wrong-salt")
        self.assertEqual(jc.verify_return(forged, "T1", 1).status, "failed")              # signature
        self.assertEqual(jc.verify_return(jc.fake_reply(f, False), "T1", 150).status, "failed")

    def test_live_and_sandbox_need_keys_and_the_switch(self):
        with self.assertRaises(payments.PaymentError):
            JazzCash("sandbox", {})
        with self.assertRaises(payments.PaymentError):
            JazzCash("live", {"merchant_id": "m", "password": "p", "integrity_salt": "s"})
        with patch.dict(os.environ, {"PAYMENTS_LIVE": "jazzcash"}):
            live = JazzCash("live", {"merchant_id": "m", "password": "p", "integrity_salt": "s"})
            self.assertTrue(live.form_url().startswith("https://payments.jazzcash.com.pk/"))
        with self.assertRaises(payments.PaymentError):
            Safepay("sandbox", {"api_key": "k"})

    def test_safepay_session_and_reporter_check(self):
        sp = Safepay("fake", {})
        start = sp.start("B1", 150, "Bill", "http://testserver/pay/return/safepay/bill/1", "http://testserver/pay/cancel/bill/1")
        self.assertEqual(start.kind, "redirect")
        self.assertIn("tracker=" + start.provider_ref, start.url)
        self.assertIn("source=hosted", start.url)
        self.assertEqual(sp.verify(start.provider_ref, 150).status, "pending")
        sp.fake_pay(start.provider_ref)
        self.assertEqual(sp.verify(start.provider_ref, 150).status, "paid")

    def test_safepay_webhook_signature(self):
        body = b'{"type":"payment.succeeded","data":{"tracker":"track_1"}}'
        good = hmac.new(b"shared", body, hashlib.sha512).hexdigest()
        self.assertTrue(webhook_signature_ok(body, good, "shared"))
        self.assertFalse(webhook_signature_ok(body, good, "other"))
        self.assertFalse(webhook_signature_ok(body + b" ", good, "shared"))


class BillPaymentTests(DbTestCase):
    def setUp(self):
        super().setUp()
        import web_gateway
        deps.reset_rate_limits()
        self.env = patch.dict(os.environ, {"BILL_PAYMENTS": "on", "BILL_PAY_TO": "Easypaisa 0300 0000000 (CODShield)",
                                           "JAZZCASH_MODE": "fake", "SAFEPAY_MODE": "fake"})
        self.env.start()
        self.client = TestClient(web_gateway.app)
        self.client.post("/api/seller/signup", json={"shop_name": "Ali Fashion", "phone": "0300 1234567", "pin": "4821"})
        self.client.post("/api/seller/products", json={"products": [{"name": "Lawn", "price": 100, "stock": 99}]})
        pid = self.client.get("/api/seller/products").json()["products"][0]["id"]
        self.client.post("/api/seller/orders", json={"customer_name": "Sana", "phone": "0321 7654321",
                                                     "address": "House 1, Street 2, Gulberg, Lahore",
                                                     "items": [{"product_id": pid, "qty": 1}]})
        # 40 shipped orders last month: 10 above the free 30, so Rs 150.
        self.q("insert into orders (seller_id,customer_id,source,total_amount) "
               "select seller_id,customer_id,'manual',100 from orders, generate_series(1,40)")
        self.q("insert into billing_events (seller_id,order_id,created_at) select seller_id,id, "
               "date_trunc('month', now()) - interval '5 days' from orders where source='manual' "
               "and id not in (select id from orders order by created_at limit 1)")
        self.month = self.q1("select to_char(date_trunc('month', timezone('Asia/Karachi', created_at)), 'YYYY-MM') "
                             "from billing_events limit 1")[0]

    def tearDown(self):
        self.client.close()
        self.env.stop()
        super().tearDown()

    def bill(self):
        return next(b for b in self.client.get("/api/seller/bills").json()["bills"] if b["month"] == self.month)

    def test_manual_screenshot_then_owner_approves(self):
        info = self.client.get("/api/seller/bills").json()
        self.assertEqual((info["enabled"], info["methods"]), (True, ["manual", "jazzcash", "safepay"]))
        self.assertEqual((self.bill()["bill_rs"], self.bill()["state"]), (150, "open"))
        bad = self.client.post(f"/api/seller/bills/{self.month}/manual?reference=TX12345", content=b"not an image",
                               headers={"Content-Type": "image/png"})
        self.assertEqual(bad.status_code, 422)
        r = self.client.post(f"/api/seller/bills/{self.month}/manual?reference=TX12345", content=PNG,
                             headers={"Content-Type": "image/png"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.bill()["state"], "submitted")
        self.assertEqual(self.q1("select amount_rs from bill_payments")[0], 150)   # from the meter, not the browser

        self.assertEqual(self.client.get("/api/admin/payments").status_code, 401)
        listing = self.client.get("/api/admin/payments", headers=ADMIN).json()["payments"]
        self.assertEqual((listing[0]["status"], listing[0]["reference"]), ("submitted", "TX12345"))
        proof = self.client.get(f"/api/admin/payments/{listing[0]['id']}/proof", headers=ADMIN)
        self.assertEqual(proof.content, PNG)
        self.assertEqual(self.client.get("/api/admin/overview", headers=ADMIN).json()["bills_to_review"], 1)
        ok = self.client.post(f"/api/admin/payments/{listing[0]['id']}", json={"decision": "approve"}, headers=ADMIN)
        self.assertEqual(ok.json()["status"], "paid")
        self.assertEqual(self.bill()["state"], "paid")
        again = self.client.post(f"/api/seller/bills/{self.month}/manual?reference=TX99999", content=PNG,
                                 headers={"Content-Type": "image/png"})
        self.assertEqual(again.json()["detail"]["code"], "already_paid")

    def test_this_month_cannot_be_paid_and_switch_off_hides_it(self):
        this_month = self.q1("select to_char(timezone('Asia/Karachi', now()), 'YYYY-MM')")[0]
        r = self.client.post(f"/api/seller/bills/{this_month}/manual?reference=TX12345", content=PNG,
                             headers={"Content-Type": "image/png"})
        self.assertEqual(r.json()["detail"]["code"], "month_not_closed")
        with patch.dict(os.environ, {"BILL_PAYMENTS": "off"}):
            self.assertEqual(self.client.get("/api/seller/bills").json(), {"enabled": False, "methods": ["manual", "jazzcash", "safepay"],
                                                                           "pay_to": "", "bills": []})

    def test_jazzcash_fake_checkout_round_trip(self):
        start = self.client.post(f"/api/seller/bills/{self.month}/start", json={"method": "jazzcash"}).json()
        self.assertEqual((start["kind"], start["url"]), ("form", "http://testserver/pay/fake/jazzcash"))
        page = self.client.post("/pay/fake/jazzcash", data=start["fields"])
        self.assertIn("TEST PAYMENT PAGE", page.text)
        forms = re.findall(r'<form method="post" action="([^"]+)">(.*?)</form>', page.text, re.S)
        action, inputs = forms[0]                       # "Pay (fake)"
        fields = dict(re.findall(r'name="([^"]+)" value="([^"]*)"', inputs))
        back = self.client.post(action.replace("http://testserver", ""), data=fields, follow_redirects=False)
        self.assertEqual(back.headers["location"], "/paid?k=bill&r=paid")
        bill = self.bill()
        # A fake payment is a test: the month still shows as open, marked as test-paid.
        self.assertEqual((bill["state"], bill["test_payment"]), ("open", True))
        # Replaying it or tampering with it changes nothing.
        tampered = {**fields, "pp_Amount": "100"}
        self.client.post(action.replace("http://testserver", ""), data=tampered, follow_redirects=False)
        self.assertEqual(self.q1("select count(*) from bill_payments where status='paid'")[0], 1)
        changed = self.client.post("/pay/fake/jazzcash", data={**start["fields"], "pp_Amount": "1"})
        self.assertEqual(changed.status_code, 400)

    def test_safepay_fake_checkout_round_trip_and_cancel(self):
        start = self.client.post(f"/api/seller/bills/{self.month}/start", json={"method": "safepay"}).json()
        self.assertEqual(start["kind"], "redirect")
        url = start["url"].replace("http://testserver", "")
        self.assertEqual(self.client.get(url).status_code, 200)
        q = dict(pair.split("=", 1) for pair in url.split("?", 1)[1].split("&"))
        from urllib.parse import unquote
        payment_return = unquote(q["redirect_url"]).replace("http://testserver", "")
        early = self.client.get(payment_return, follow_redirects=False)     # not paid yet
        self.assertEqual(early.headers["location"], "/paid?k=bill&r=pending")
        paid = self.client.post(f"/pay/fake/safepay/pay?tracker={q['tracker']}&redirect_url={q['redirect_url']}",
                                follow_redirects=False)
        done = self.client.get(paid.headers["location"].replace("http://testserver", ""), follow_redirects=False)
        self.assertEqual(done.headers["location"], "/paid?k=bill&r=paid")
        # Webhook for the same tracker: verified with Safepay (fake), idempotent.
        hook = self.client.post("/api/hooks/safepay", content=json.dumps({"type": "payment.succeeded", "data": {"tracker": q["tracker"]}}))
        self.assertEqual(hook.json(), {"ok": True})
        self.assertEqual(self.q1("select count(*) from bill_payments where status='paid'")[0], 1)

        second = self.client.post(f"/api/seller/bills/{self.month}/start", json={"method": "safepay"}).json()
        cancel = dict(pair.split("=", 1) for pair in second["url"].split("?", 1)[1].split("&"))["cancel_url"]
        r = self.client.get(unquote(cancel).replace("http://testserver", ""), follow_redirects=False)
        self.assertEqual(r.headers["location"], "/paid?k=bill&r=cancelled")
        self.assertEqual(self.q1("select count(*) from bill_payments where status='failed'")[0], 1)
        evil = self.client.get("/pay/fake/safepay?tracker=t&redirect_url=https://evil.example/x&cancel_url=https://evil.example/y")
        self.assertEqual(evil.status_code, 400)


if __name__ == "__main__":
    unittest.main()
