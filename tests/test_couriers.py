"""Courier adapters against recorded responses (fixtures/), polling, webhooks, labels.

The recorded responses come from TCS's official manual and, for the other couriers,
from community client code (each fixture says which). Every test runs the adapter's
real request-building and reply-parsing code through replay.transport()."""
import json
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import couriers
import deps
import replay
from couriers import Shipment
from tests.pgtest import DbTestCase

SHIP = Shipment(order_id="00000000-0000-0000-0000-000000000001", seller_name="Ali Fashion",
                customer_name="Ayesha Khan", customer_phone="+923217654321",
                address="House 9, Street 1, F-7, Islamabad", city="Islamabad", cod_amount=2500,
                items_text="1 x Lawn suit", reference="ABC123",
                items=[{"name": "Lawn suit", "qty": 1, "unit_price": 2500}])
TCS_CONFIG = {"account_no": "04011K1", "cost_center_code": "Test-01", "shipper_name": "Ali Fashion",
              "pickup_address": "Shop 1, Liberty Market, Lahore", "pickup_city": "Lahore",
              "pickup_mobile": "03001234567"}
TCS_SECRETS = {"client_id": "205659575", "client_secret": "s", "username": "u", "password": "p"}


def error_fixture(courier, name):
    return json.loads((replay.ROOT / courier / "errors" / f"{name}.json").read_text(encoding="utf-8"))


class AdapterTests(unittest.TestCase):
    def setUp(self):
        replay.reset()

    def test_tcs_books_with_the_documented_body(self):
        sent = []
        tcs = couriers.adapter_class("tcs")("fake", TCS_CONFIG, TCS_SECRETS,
                                            transport=replay.transport("tcs", record=sent))
        booking = tcs.book(SHIP)
        self.assertTrue(booking.tracking_no.isdigit())
        create = next(r for r in sent if r.url.path.endswith("/ecom/api/booking/create"))
        body = json.loads(create.content)
        self.assertEqual(create.headers["authorization"], "Bearer fake-bearer-token")
        self.assertEqual(body["accesstoken"], "fake-access-token")
        self.assertEqual(body["shipmentinfo"]["codamount"], 2500)
        self.assertEqual(body["shipmentinfo"]["currency"], "PKR")
        self.assertEqual(body["consigneeinfo"]["mobile"], "03217654321")
        self.assertEqual((body["consigneeinfo"]["firstname"], body["consigneeinfo"]["middlename"]), ("Ayesha", "Khan"))
        self.assertEqual(body["shipperinfo"]["tcsaccount"], "04011K1")
        self.assertEqual(body["shipmentinfo"]["skus"][0]["unitprice"], 2500)
        self.assertEqual(create.url.host, "devconnect.tcscourier.com")   # fake mode uses the UAT host shape

    def test_tcs_tracking_moves_then_delivers_and_returns_map(self):
        tcs = couriers.adapter_class("tcs")("fake", TCS_CONFIG, TCS_SECRETS)
        first = tcs.track("779412326902")
        self.assertEqual((first.raw_status, first.mapped), ("Awaiting Receiver Collection", None))
        second = tcs.track("779412326902")
        self.assertEqual((second.raw_status, second.mapped), ("Delivered", "delivered"))
        self.assertIn("Out For Delivery", [text for _, text in second.events])
        returned = couriers.adapter_class("tcs")("fake", TCS_CONFIG, TCS_SECRETS, transport=replay.transport(
            "tcs", overrides={"track": error_fixture("tcs", "track_returned")}))
        self.assertEqual(returned.track("779412323079").mapped, "returned")

    def test_tcs_errors_are_safe_messages(self):
        failing = couriers.adapter_class("tcs")("fake", TCS_CONFIG, TCS_SECRETS, transport=replay.transport(
            "tcs", overrides={"book": error_fixture("tcs", "book_failed")}))
        with self.assertRaises(couriers.CourierError) as err:
            failing.book(SHIP)
        self.assertIn("Summary of error", str(err.exception))
        self.assertNotIn("Ayesha", str(err.exception))
        missing = couriers.adapter_class("tcs")("fake", TCS_CONFIG, TCS_SECRETS, transport=replay.transport(
            "tcs", overrides={"track": error_fixture("tcs", "track_missing")}))
        with self.assertRaises(couriers.CourierError):
            missing.track("1")
        no_auth = couriers.adapter_class("tcs")("fake", TCS_CONFIG, TCS_SECRETS, transport=replay.transport(
            "tcs", overrides={"auth": error_fixture("tcs", "auth_failed")}))
        with self.assertRaises(couriers.CourierError):
            no_auth.check()

    def test_tcs_cancel_and_label(self):
        tcs = couriers.adapter_class("tcs")("fake", TCS_CONFIG, TCS_SECRETS)
        self.assertTrue(tcs.cancel("173000008151"))
        kind, pdf = tcs.label("99555303992")
        self.assertEqual(kind, "pdf")
        self.assertTrue(pdf.startswith(b"%PDF"))
        refused = couriers.adapter_class("tcs")("fake", TCS_CONFIG, TCS_SECRETS, transport=replay.transport(
            "tcs", overrides={"cancel": error_fixture("tcs", "cancel_failed")}))
        with self.assertRaises(couriers.CourierError):
            refused.cancel("1")

    def test_leopards_books_with_city_ids_and_tracks(self):
        sent = []
        leo = couriers.adapter_class("leopards")("fake", {"origin_city": 789, "shipper_name": "Ali",
                                                           "shipper_phone": "03001234567", "shipper_address": "Liberty"},
                                                 {"api_key": "k", "api_password": "p"},
                                                 transport=replay.transport("leopards", record=sent))
        booking = leo.book(SHIP)
        self.assertTrue(booking.tracking_no.startswith("LE"))
        self.assertTrue(booking.label_url)
        book = next(r for r in sent if r.url.path.endswith("/bookPacket/format/json/"))
        form = dict(pair.split("=", 1) for pair in book.content.decode().split("&"))
        self.assertEqual((form["destination_city"], form["booked_packet_collect_amount"], form["api_key"]), ("3", "2500", "k"))
        self.assertEqual(leo.track(booking.tracking_no).mapped, None)
        self.assertEqual(leo.track(booking.tracking_no).mapped, "delivered")
        with self.assertRaises(couriers.CourierError):
            leo.book(Shipment(**{**SHIP.__dict__, "city": "Atlantis"}))
        refused = couriers.adapter_class("leopards")("fake", {}, {"api_key": "k", "api_password": "p"},
                                                     transport=replay.transport("leopards", overrides={
                                                         "cities": error_fixture("leopards", "refused")}))
        with self.assertRaises(couriers.CourierError) as err:
            refused.check()
        self.assertIn("Invalid API Key", str(err.exception))

    def test_postex_trax_and_mnp(self):
        sent = []
        postex = couriers.adapter_class("postex")("fake", {}, {"token": "tok"},
                                                  transport=replay.transport("postex", record=sent))
        booking = postex.book(SHIP)
        body = json.loads(sent[-1].content)
        self.assertEqual(sent[-1].headers["token"], "tok")
        self.assertEqual((body["orderRefNumber"], body["invoicePayment"], body["cityName"]), ("ABC123", 2500, "Islamabad"))
        self.assertEqual(postex.track(booking.tracking_no).mapped, None)
        self.assertEqual(postex.track(booking.tracking_no).mapped, "delivered")
        with self.assertRaises(couriers.CourierError):
            postex.cancel(booking.tracking_no)

        trax = couriers.adapter_class("trax")("fake", {}, {"api_key": "key"})
        self.assertFalse(trax.CAN_BOOK)
        self.assertEqual(trax.track("201234567890").raw_status, "Arrived at Origin Facility")
        self.assertEqual(trax.track("201234567890").mapped, "delivered")
        self.assertEqual(trax.label("201234567890")[0], "pdf")

        mnp = couriers.adapter_class("mnp")("fake", {"account_no": "A1"}, {"username": "u", "password": "p"})
        self.assertTrue(mnp.book(SHIP).tracking_no)
        live_mnp = couriers.adapter_class("mnp")("sandbox", {"account_no": "A1"}, {"username": "u", "password": "p"})
        with self.assertRaises(couriers.CourierError):     # no M&P server address until M&P gives one
            live_mnp.book(SHIP)

    def test_live_mode_needs_the_owner_switch(self):
        with self.assertRaises(couriers.CourierError):
            couriers.adapter_class("tcs")("live", TCS_CONFIG, TCS_SECRETS)
        with patch.dict(os.environ, {"COURIERS_LIVE": "tcs"}):
            live = couriers.adapter_class("tcs")("live", TCS_CONFIG, TCS_SECRETS)
            self.assertEqual(live.base, "https://ociconnect.tcscourier.com")
        with self.assertRaises(couriers.CourierError):
            couriers.adapter_class("postex")("sandbox", {}, {"token": "t"}).base   # PostEx has no sandbox

    def test_status_words(self):
        m = couriers.map_status_text
        self.assertEqual([m("Delivered"), m("Shipment Delivered"), m("Out For Delivery"), m("Returned to shipper"),
                          m("Being Return"), m("Refused by consignee"), m("Delivered to Shipper"), m("")],
                         ["delivered", "delivered", None, "returned", None, "refused", "returned", None])
        self.assertEqual([couriers.code_for_name(n) for n in ("TCS", "Leopards Courier", "M & P", "trax", "Sonic", "DHL")],
                         ["tcs", "leopards", "mnp", "trax", "trax", None])


GOOD_ADDRESS = "House 12, Street 4, Block C, Gulberg III, Lahore"


class CourierFlowTests(DbTestCase):
    def setUp(self):
        super().setUp()
        replay.reset()
        import web_gateway
        deps.reset_rate_limits()
        self.env = patch.dict(os.environ, {"COURIER_PROVIDER": "", "CALL_PROVIDER": "",
                                           "COURIER_FIRST_POLL_MINUTES": "0"})
        self.env.start()
        self.client = TestClient(web_gateway.app)
        r = self.client.post("/api/seller/signup", json={"shop_name": "Ali Fashion", "phone": "0300 1234567", "pin": "4821"})
        self.assertEqual(r.status_code, 200, r.text)
        rows = [{"name": "Lawn suit", "price": 2500, "stock": 10}]
        self.client.post("/api/seller/products", json={"products": rows})
        self.product = self.client.get("/api/seller/products").json()["products"][0]["id"]

    def tearDown(self):
        self.client.close()
        self.env.stop()
        super().tearDown()

    def order(self, address=GOOD_ADDRESS):
        quote = self.client.post("/api/shop/ali-fashion/quote", json={"items": [{"product_id": self.product, "qty": 1}]})
        r = self.client.post("/api/shop/ali-fashion/order", json={
            "items": [{"product_id": self.product, "qty": 1}], "customer_name": "Ayesha Khan",
            "phone": "0321 7654321", "address": address, "expected_total": quote.json()["total"]})
        self.drain()
        ref = r.json()["ref"]
        return next(o for o in self.client.get("/api/seller/orders?view=all").json()["orders"] if o["ref"] == ref)

    def save_tcs(self):
        r = self.client.put("/api/seller/connections/courier/tcs", json={"mode": "fake", "config": TCS_CONFIG,
                                                                         "secrets": TCS_SECRETS})
        self.assertEqual(r.status_code, 200, r.text)

    def test_tcs_account_book_track_until_delivered(self):
        self.save_tcs()
        listing = self.client.get("/api/seller/connections").json()
        tcs = next(c for c in listing["couriers"] if c["code"] == "tcs")
        self.assertEqual(tcs["saved"]["secrets"]["client_secret"], "••••")    # never sent back in full
        self.assertNotIn("205659575", json.dumps(listing))
        self.assertEqual(self.client.post("/api/seller/connections/courier/tcs/test").status_code, 200)
        self.assertEqual(self.client.put("/api/seller/settings", json={"courier": "tcs"}).status_code, 200)

        o = self.order()
        self.assertEqual(o["status"], "cleared")
        ship = self.client.post(f"/api/seller/orders/{o['id']}/ship", json={})
        self.assertEqual(ship.status_code, 200, ship.text)
        detail = self.client.get(f"/api/seller/orders/{o['id']}").json()
        self.assertEqual((detail["delivery"]["courier"], detail["delivery"]["api"]), ("TCS", "tcs"))
        self.assertTrue(detail["delivery"]["can_label"])
        label = self.client.get(f"/api/seller/orders/{o['id']}/label")
        self.assertEqual((label.status_code, label.headers["content-type"]), (200, "application/pdf"))

        import courier_sync
        self.assertEqual(courier_sync.poll_due(self.conn), 1)        # in transit
        detail = self.client.get(f"/api/seller/orders/{o['id']}").json()
        self.assertEqual((detail["status"], detail["delivery"]["courier_status"]), ("dispatched", "Awaiting Receiver Collection"))
        self.q("update deliveries set next_poll_at=now()")
        courier_sync.poll_due(self.conn)                              # delivered
        detail = self.client.get(f"/api/seller/orders/{o['id']}").json()
        self.assertEqual(detail["status"], "delivered")
        self.assertEqual([e["status"] for e in detail["tracking"]], ["Delivered", "Awaiting Receiver Collection"])
        self.assertEqual(self.q1("select outcome_source, next_poll_at from deliveries")[0:2], ("courier", None))
        # The seller's own tap afterwards changes nothing (one outcome per order).
        self.assertEqual(self.client.post(f"/api/seller/orders/{o['id']}/outcome", json={"outcome": "returned"}).status_code, 409)

    def test_manual_booking_with_saved_account_is_still_tracked(self):
        self.save_tcs()
        o = self.order()
        self.client.post(f"/api/seller/orders/{o['id']}/ship", json={"courier_name": "TCS", "tracking_no": "779412326902"})
        self.assertEqual(self.q1("select courier_code, tracking_no from deliveries"), ("tcs", "779412326902"))
        r = self.client.post(f"/api/seller/orders/{o['id']}/track")
        self.assertEqual(r.json()["courier_status"], "Awaiting Receiver Collection")

    def test_polling_failures_back_off_and_stop(self):
        self.save_tcs()
        o = self.order()
        self.client.post(f"/api/seller/orders/{o['id']}/ship", json={"courier_name": "TCS", "tracking_no": "1"})
        import courier_sync
        broken = replay.transport("tcs", overrides={"track": error_fixture("tcs", "track_missing")})
        courier_sync.poll_due(self.conn, transport=broken)
        failures, error, later = self.q1("select poll_failures, last_poll_error, next_poll_at > now() from deliveries")
        self.assertEqual((failures, later), (1, True))
        self.assertIn("no tracking", error)
        self.q("update deliveries set poll_failures=11, next_poll_at=now()")
        courier_sync.poll_due(self.conn, transport=broken)
        self.assertEqual(self.q1("select poll_failures, next_poll_at from deliveries"), (12, None))
        self.assertEqual(self.client.get(f"/api/seller/orders/{o['id']}").json()["status"], "dispatched")

    def test_webhook_is_only_a_nudge(self):
        self.client.put("/api/seller/connections/courier/leopards", json={"mode": "fake", "config": {
            "origin_city": 789, "shipper_name": "Ali", "shipper_phone": "03001234567", "shipper_address": "Liberty"},
            "secrets": {"api_key": "k", "api_password": "p"}})
        self.client.put("/api/seller/settings", json={"courier": "leopards"})
        o = self.order()
        self.client.post(f"/api/seller/orders/{o['id']}/ship", json={})
        tracking = self.q1("select tracking_no from deliveries")[0]
        hook = next(c for c in self.client.get("/api/seller/connections").json()["couriers"]
                    if c["code"] == "leopards")["saved"]["hook_url"]
        path = hook.replace("http://testserver", "")
        # A forged "Delivered" push does not decide anything: the courier's tracking does.
        r = self.client.post(path, json={"cn_number": tracking, "status": "Delivered"})
        self.assertEqual(r.json()["checked"], 1)
        self.assertEqual(self.client.get(f"/api/seller/orders/{o['id']}").json()["status"], "dispatched")
        self.assertEqual(self.client.post(path.rsplit("/", 1)[0] + "/wrongtoken", json={}).status_code, 404)
        self.client.post(path, data={"track_numbers": tracking})
        self.assertEqual(self.client.get(f"/api/seller/orders/{o['id']}").json()["status"], "delivered")

    def test_couriers_that_cannot_book_are_refused_as_booking_choice(self):
        self.client.put("/api/seller/connections/courier/trax", json={"mode": "fake", "secrets": {"api_key": "k"}})
        r = self.client.put("/api/seller/settings", json={"courier": "trax"})
        self.assertEqual((r.status_code, r.json()["detail"]), (409, "courier_cannot_book"))
        live = self.client.put("/api/seller/connections/courier/tcs", json={"mode": "live", "config": TCS_CONFIG})
        self.assertEqual(live.status_code, 409)


if __name__ == "__main__":
    unittest.main()
