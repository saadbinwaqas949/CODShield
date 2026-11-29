"""PostEx (Pakistan) merchant API.

PostEx publishes no public spec. Facts used, all read 2026-11-29:
- apis.io mirror of the API: base https://api.postex.pk/services/integration/api/order,
  POST /v3/create-order, GET /v1/track-order/{trackingNumber}, merchant token in a
  `token` header.
- PostEx "COD Partner Portal API Integration Guide V1.1" (a copy on Scribd; only the
  search-engine excerpt was readable): token header mandatory; create-order body has
  customerName, customerPhone, deliveryAddress, invoicePayment, orderDetail, orderRefNumber.
- Community package cw-alihyder/post-ex README: cityName, items, orderType "Normal";
  replies carry statusCode ("200") and dist.trackingNumber; tracking dist.transactionStatus.

No sandbox server is published, so only fake and live modes exist. Cancel and airway
bills are not offered: their paths are not in anything we could read.
"""
from couriers import ApiCourier, Booking, CourierError, Shipment, TrackResult, map_status_text, pk_local_mobile


class PostEx(ApiCourier):
    code = "postex"
    NAME = "PostEx"
    BASE = {"live": "https://api.postex.pk/services/integration/api/order"}
    SECRET_FIELDS = ("token",)
    CONFIG_FIELDS = ("pickup_address_code",)
    CAN_CANCEL = False
    CAN_LABEL = False
    FAKE_DIGITS = 12
    SPEC = {
        "source": "apis.io mirror (paths, token header) + PostEx partner guide V1.1 excerpt (create-order "
                  "field names) + cw-alihyder/post-ex README (cityName, items, orderType, reply fields); 2026-11-29",
        "verified_from_docs": ["create-order field names listed in the guide excerpt", "token header"],
        "unverified": [
            "cityName, items (we send the number of pieces) and orderType come from a community README.",
            "PostEx's status words: no list is published; only final words change the order.",
            "No sandbox: test by booking one real parcel and cancelling it in the PostEx portal.",
        ],
    }

    def _headers(self):
        self.need("token", secret=True)
        return {"token": self.secrets["token"], "Content-Type": "application/json"}

    def check(self):
        # Tracking an unknown number proves the token is accepted (401 otherwise).
        r = self._http("GET", "v1/track-order/0", headers=self._headers())
        if r.status_code in (401, 403):
            raise CourierError("PostEx: the token was not accepted")
        return True

    def book(self, s: Shipment) -> Booking:
        if not (s.city or "").strip():
            raise CourierError("PostEx needs the customer's city; add it to the address.")
        body = {
            "orderRefNumber": s.reference[:50],
            "invoicePayment": int(round(s.cod_amount)),
            "orderDetail": s.items_text[:250],
            "customerName": (s.customer_name or "Customer")[:100],
            "customerPhone": pk_local_mobile(s.customer_phone),
            "deliveryAddress": s.address[:250],
            "cityName": s.city,
            "items": max(1, sum(int(i.get("qty", 1)) for i in s.items) if s.items else 1),
            "orderType": "Normal",
        }
        if self.config.get("pickup_address_code"):
            body["pickupAddressCode"] = self.config["pickup_address_code"]
        r = self._http("POST", "v3/create-order", headers=self._headers(), json=body, retries=0)
        data = self._json(r, "booking") or {}
        number = str(((data.get("dist") or {}).get("trackingNumber")) or "").strip()
        if str(data.get("statusCode")) != "200" or not number:
            raise CourierError(f"PostEx did not accept the booking: {str(data.get('statusMessage') or r.status_code)[:160]}")
        return Booking(courier=self.NAME, tracking_no=number, mode=self.mode, courier_code=self.code)

    def track(self, tracking_no) -> TrackResult:
        r = self._http("GET", f"v1/track-order/{tracking_no}", headers=self._headers())
        data = self._json(r, "tracking") or {}
        dist = data.get("dist") or {}
        if str(data.get("statusCode")) != "200" or not dist:
            raise CourierError(f"PostEx has no tracking for this number ({str(data.get('statusMessage') or r.status_code)[:120]})")
        raw = str(dist.get("transactionStatus") or "").strip()
        history = dist.get("transactionStatusHistory") or []
        events = [(h.get("updatedAt") or h.get("modifiedDatetime"), h.get("transactionStatusMessage") or h.get("transactionStatus"))
                  for h in history if isinstance(h, dict)]
        return TrackResult(raw_status=raw, mapped=map_status_text(raw), events=events)
