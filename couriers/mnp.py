"""M&P (Muller & Phipps, mulphilog) courier.

M&P gives its REST API document only on request (contact@mulphilog.com). The only
readable source on 2026-11-29 was the community TypeScript client
github.com/hammadmajid/mulphilog (README says "WIP ... may not be fully functional"):
- POST /mycodapi/api/Booking/InsertBookingData with username/password in the JSON body
  and the booking fields below;
- GET /api/CNTracking?consignment=<cn>&id=<tracking id>.
Its base URLs and the tracking id live in a config file we could not read, so live and
sandbox modes need both from M&P (Settings: base_url and tracking_id). Until then only
fake mode works; reply field names in the fixtures come from that client's README.
"""
from couriers import ApiCourier, Booking, CourierError, Shipment, TrackResult, map_status_text, pk_local_mobile


class MnP(ApiCourier):
    code = "mnp"
    NAME = "M&P"
    BASE = {}      # unknown: M&P must supply it (config base_url)
    SECRET_FIELDS = ("username", "password")
    CONFIG_FIELDS = ("base_url", "tracking_id", "account_no", "location_id", "service")
    REQUIRED_CONFIG = ("account_no",)
    CAN_CANCEL = False
    CAN_LABEL = False
    SPEC = {
        "source": "community client hammadmajid/mulphilog (booking.ts, tracking.ts, README); 2026-11-29",
        "verified_from_docs": [],
        "from_community_code": ["booking path and field names", "tracking path and parameters"],
        "unverified": ["M&P's server address and tracking id (must come from M&P)",
                       "reply field names (README only)", "status words"],
    }

    @property
    def base(self):
        if self.mode == "fake":
            return "https://mnp.fake.invalid"
        if not self.config.get("base_url"):
            raise CourierError("M&P: add the API address M&P gave you in Settings (base_url).")
        return self.config["base_url"].rstrip("/")

    def check(self):
        self.need("username", "password", secret=True)
        self.need("account_no")
        self.base
        return True

    def book(self, s: Shipment) -> Booking:
        self.need("username", "password", secret=True)
        self.need(*self.REQUIRED_CONFIG)
        if not (s.city or "").strip():
            raise CourierError("M&P needs the customer's city; add it to the address.")
        c = self.config
        body = {
            "username": self.secrets["username"], "password": self.secrets["password"],
            "consigneeName": (s.customer_name or "Customer")[:100], "consigneeAddress": s.address[:250],
            "consigneeMobNo": pk_local_mobile(s.customer_phone), "consigneeEmail": "",
            "destinationCityName": s.city, "pieces": 1, "weight": 0.5,
            "codAmount": int(round(s.cod_amount)), "custRefNo": s.reference[:50],
            "productDetails": s.items_text[:50], "fragile": "NO", "service": c.get("service") or "Overnight",
            "remarks": "", "insuranceValue": "0", "locationID": str(c.get("location_id") or "")[:10],
            "AccountNo": c["account_no"][:50], "InsertType": "1",
        }
        r = self._http("POST", "mycodapi/api/Booking/InsertBookingData", json=body, retries=0)
        data = self._json(r, "booking")
        row = data[0] if isinstance(data, list) and data else data if isinstance(data, dict) else {}
        number = str(row.get("orderReferenceId") or row.get("consignmentNo") or "").strip()
        if not number:
            raise CourierError(f"M&P did not accept the booking: {str(row.get('message') or r.status_code)[:160]}")
        return Booking(courier=self.NAME, tracking_no=number, mode=self.mode, courier_code=self.code)

    def track(self, tracking_no) -> TrackResult:
        if self.mode != "fake" and not self.config.get("tracking_id"):
            raise CourierError("M&P: add the tracking id M&P gave you in Settings (tracking_id).")
        r = self._http("GET", "api/CNTracking",
                       params={"consignment": tracking_no, "id": self.config.get("tracking_id") or "fake"})
        data = self._json(r, "tracking")
        row = data[0] if isinstance(data, list) and data else data if isinstance(data, dict) else {}
        history = ((row.get("shipment") or {}).get("trackingHistory")) or []
        if not history:
            raise CourierError("M&P has no tracking for this number yet")
        raw = str(history[0].get("trackingStatus") or "").strip()
        events = [(h.get("dateTime"), h.get("trackingStatus")) for h in history if isinstance(h, dict)]
        return TrackResult(raw_status=raw, mapped=map_status_text(raw), events=events)
