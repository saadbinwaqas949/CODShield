"""TCS (Pakistan) through TCS's e-commerce API.

Source: TCS "API User Guide Version 1.0" (https://envio.tcscourier.com/COD-API-UserManual.pdf),
read 2026-11-29 — the only one of our couriers with a public official manual.
Swagger pages: https://devconnect.tcscourier.com/ecom/index.html (UAT) and
https://ociconnect.tcscourier.com/ecom/index.html (production).

Two credentials, both "provided by TCS":
- clientid + clientsecret  -> GET /auth/api/auth           -> result.accessToken (Bearer header)
- username + password      -> GET /ecom/api/authentication/token -> accesstoken (sent in bodies)
Production access needs a passed UAT phase (manual, page 3).
"""
from datetime import datetime, timedelta, timezone

from couriers import ApiCourier, Booking, CourierError, Shipment, TrackResult, map_status_text, pk_local_mobile

PK = timezone(timedelta(hours=5))


class TCS(ApiCourier):
    code = "tcs"
    NAME = "TCS"
    BASE = {"sandbox": "https://devconnect.tcscourier.com", "live": "https://ociconnect.tcscourier.com"}
    SECRET_FIELDS = ("client_id", "client_secret", "username", "password")
    CONFIG_FIELDS = ("account_no", "cost_center_code", "shipper_name", "pickup_address", "pickup_city",
                     "pickup_mobile", "service_code", "weight_kg")
    REQUIRED_CONFIG = ("account_no", "cost_center_code", "shipper_name", "pickup_address", "pickup_city",
                       "pickup_mobile")
    SPEC = {
        "source": "TCS API User Guide v1.0 (official PDF, envio.tcscourier.com), read 2026-11-29",
        "verified_from_docs": ["auth and token endpoints", "booking create fields and reply",
                               "cancel", "label (PDF)", "tracking reply", "status codes OK and RO"],
        "unverified": [
            "The manual shows GET requests with a JSON body; we send it as the body and as query "
            "parameters. Untested against the server.",
            "The cancel field is read as 'consignmentNumber' from the PDF text (spacing lost in the PDF).",
            "Status words beyond the manual's examples; unknown words keep the order dispatched.",
        ],
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._bearer = None
        self._access = None

    # ---------- tokens ----------
    def bearer(self):
        if self._bearer:
            return self._bearer
        self.need("client_id", "client_secret", secret=True)
        body = {"clientid": self.secrets["client_id"], "clientsecret": self.secrets["client_secret"]}
        r = self._http("GET", "auth/api/auth", json=body)
        data = self._json(r, "sign-in")
        token = ((data or {}).get("result") or {}).get("accessToken")
        if r.status_code != 200 or not token:
            raise CourierError("TCS: client id or secret was not accepted")
        self._bearer = token
        return token

    def access_token(self):
        if self._access:
            return self._access
        self.need("username", "password", secret=True)
        body = {"username": self.secrets["username"], "password": self.secrets["password"]}
        r = self._http("GET", "ecom/api/authentication/token", json=body)
        data = self._json(r, "sign-in")
        token = (data or {}).get("accesstoken")
        if r.status_code != 200 or not token:
            raise CourierError("TCS: username or password was not accepted")
        self._access = token
        return token

    def _headers(self):
        return {"Authorization": f"Bearer {self.bearer()}", "Accept": "application/json"}

    def check(self):
        self.bearer()
        self.access_token()
        return True

    # ---------- booking ----------
    def booking_body(self, s: Shipment):
        self.need(*self.REQUIRED_CONFIG)
        if not (s.city or "").strip():
            raise CourierError("TCS needs the customer's city; add it to the address.")
        c = self.config
        names = (s.customer_name or "Customer").split()
        first = names[0][:50]
        middle = (" ".join(names[1:]) or first)[:50]
        weight = float(c.get("weight_kg") or 0.5)
        lines = s.items or [{"name": s.items_text, "qty": 1, "unit_price": s.cod_amount}]
        return {
            "accesstoken": self.access_token(),
            "consignmentno": "",
            "shipperinfo": {
                "tcsaccount": c["account_no"], "shippername": c["shipper_name"][:50],
                "address1": c["pickup_address"][:120], "countrycode": "PK", "countryname": "Pakistan",
                "cityname": c["pickup_city"][:50], "mobile": pk_local_mobile(c["pickup_mobile"]),
            },
            "consigneeinfo": {
                "firstname": first, "middlename": middle, "lastname": "",
                "address1": s.address[:120], "countrycode": "PK", "countryname": "Pakistan",
                "cityname": s.city[:50], "mobile": pk_local_mobile(s.customer_phone),
            },
            "vendorinfo": {},
            "shipmentinfo": {
                "costcentercode": c["cost_center_code"], "referenceno": s.reference[:50],
                "contentdesc": s.items_text[:999], "servicecode": c.get("service_code") or "O",
                "shipmentdate": datetime.now(PK).strftime("%d/%m/%Y %H:%M:%S"),
                "currency": "PKR", "codamount": int(round(s.cod_amount)),
                "weightinkg": weight, "pieces": 1, "fragile": False, "remarks": s.items_text[:500],
                "skus": [{"description": str(i.get("name", ""))[:200], "quantity": int(i.get("qty", 1)),
                          "weight": weight, "uom": "KG", "unitprice": max(1, int(round(float(i.get("unit_price", 1)))))}
                         for i in lines],
            },
        }

    def book(self, s: Shipment) -> Booking:
        r = self._http("POST", "ecom/api/booking/create", headers=self._headers(), json=self.booking_body(s),
                       retries=0)  # never resend a booking automatically
        data = self._json(r, "booking")
        cn = str((data or {}).get("consignmentNo") or "").strip()
        if r.status_code != 200 or not cn or (data or {}).get("status") is False:
            raise CourierError(f"TCS did not accept the booking: {_tcs_message(data)}")
        return Booking(courier=self.NAME, tracking_no=cn, mode=self.mode, courier_code=self.code)

    # ---------- tracking ----------
    def track(self, tracking_no) -> TrackResult:
        body = {"consignee": tracking_no}
        r = self._http("GET", "tracking/api/Tracking/GetDynamicTrackDetail", headers=self._headers(),
                       json=body, params=body)
        data = self._json(r, "tracking") or {}
        delivery = data.get("deliveryinfo") or []
        checkpoints = data.get("checkpoints") or []
        if not delivery and not checkpoints:
            raise CourierError(f"TCS has no tracking for this number yet ({_tcs_message(data)})")
        events = [(c.get("datetime"), c.get("status")) for c in checkpoints if c.get("status")]
        latest = delivery[0] if delivery else {}
        raw = (latest.get("status") or (checkpoints[0].get("status") if checkpoints else "") or "").strip()
        code = (latest.get("code") or "").strip().upper()
        mapped = {"OK": "delivered", "RO": "returned"}.get(code) or map_status_text(raw)
        return TrackResult(raw_status=raw or code, mapped=mapped, events=events)

    def cancel(self, tracking_no) -> bool:
        body = {"consignmentNumber": tracking_no, "accesstoken": self.access_token()}
        r = self._http("POST", "ecom/api/booking/cancel", headers=self._headers(), json=body, retries=0)
        data = self._json(r, "cancel") or {}
        if str(data.get("message", "")).strip().upper() != "SUCCESS":
            raise CourierError(f"TCS did not cancel it: {_tcs_message(data)}")
        return True

    def label(self, tracking_no, label_url=None):
        body = {"consignmentno": tracking_no, "shipperdetail": "true", "accesstoken": self.access_token()}
        r = self._http("GET", "ecom/api/print/label", headers=self._headers(), json=body, params=body)
        if r.headers.get("content-type", "").startswith("application/pdf"):
            return "pdf", r.content
        raise CourierError(f"TCS label: {_tcs_message(self._json(r, 'label'))}")


def _tcs_message(data):
    if not isinstance(data, dict):
        return "no details"
    return str(data.get("message") or data.get("shipmentsummary") or data.get("status") or "no details")[:160]
