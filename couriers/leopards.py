"""Leopards Courier (Pakistan) merchant API.

Leopards publishes no public API document; merchants find it inside the eCom portal
(API Settings -> API Management). What this adapter knows comes from reading two
open-source clients on 2026-11-29:
  github.com/developifynet/leopardscod-php   (LeopardsCODClient.php)
  github.com/ahid-technologies/leopards-courier (LeopardsCourier.php, Requests/*)
Both agree on the hosts, the /format/json/ paths and api_key + api_password in the body.

Leopards also offers status push to merchants (per the owner's brief). Its payload is
not documented anywhere we can read, so /api/hooks/courier/leopards/<token> treats any
call as a nudge and re-checks the parcels it mentions through trackBookedPacket.
"""
from couriers import ApiCourier, Booking, CourierError, Shipment, TrackResult, map_status_text, pk_local_mobile


class Leopards(ApiCourier):
    code = "leopards"
    NAME = "Leopards"
    BASE = {"sandbox": "https://merchantapistaging.leopardscourier.com/api",
            "live": "https://merchantapi.leopardscourier.com/api"}
    SECRET_FIELDS = ("api_key", "api_password")
    CONFIG_FIELDS = ("origin_city", "shipper_name", "shipper_phone", "shipper_address", "shipper_email",
                     "weight_grams")
    REQUIRED_CONFIG = ("origin_city", "shipper_name", "shipper_phone", "shipper_address")
    SPEC = {
        "source": "open-source clients developifynet/leopardscod-php and ahid-technologies/leopards-courier "
                  "(read 2026-11-29); Leopards' own document is only inside the merchant portal",
        "verified_from_docs": [],
        "from_community_code": ["hosts", "bookPacket / trackBookedPacket / cancelBookedPackets / getAllCities paths",
                                "api_key + api_password in the body", "booking field names",
                                "reply fields status, error, track_number, slip_link, packet_list, city_list"],
        "unverified": [
            "Weight unit (we send grams in booked_packet_weight).",
            "Field names inside city_list and packet_list items (we look for id/name and booked_packet_status/status).",
            "Status words; only final words (delivered, returned to shipper, refused) change the order.",
            "Status push payload; we only use a push as a reason to re-check through tracking.",
        ],
    }

    def _auth(self):
        self.need("api_key", "api_password", secret=True)
        return {"api_key": self.secrets["api_key"], "api_password": self.secrets["api_password"]}

    def _post(self, op, fields, retries=2):
        r = self._http("POST", f"{op}/format/json/", data={**self._auth(), **fields}, retries=retries)
        data = self._json(r, op) or {}
        if str(data.get("status")) not in ("1", "True", "true"):
            raise CourierError(f"Leopards: {str(data.get('error') or 'request refused')[:160]}")
        return data

    def check(self):
        self.cities()
        return True

    def cities(self):
        data = self._post("getAllCities", {})
        return data.get("city_list") or []

    def city_id(self, name):
        wanted = " ".join((name or "").lower().split())
        for city in self.cities():
            if not isinstance(city, dict):
                continue
            values = [" ".join(str(v).lower().split()) for v in city.values() if isinstance(v, str)]
            if wanted and wanted in values:
                return city.get("id") or city.get("city_id")
        raise CourierError(f"Leopards does not list the city '{name}'. Check the city in the address.")

    def book(self, s: Shipment) -> Booking:
        self.need(*self.REQUIRED_CONFIG)
        if not (s.city or "").strip():
            raise CourierError("Leopards needs the customer's city; add it to the address.")
        c = self.config
        fields = {
            "booked_packet_weight": int(c.get("weight_grams") or 500),
            "booked_packet_no_piece": 1,
            "booked_packet_collect_amount": int(round(s.cod_amount)),
            "booked_packet_order_id": s.reference[:50],
            "origin_city": c["origin_city"],
            "destination_city": self.city_id(s.city),
            "shipment_name_eng": c["shipper_name"][:100],
            "shipment_email": c.get("shipper_email") or "",
            "shipment_phone": pk_local_mobile(c["shipper_phone"]),
            "shipment_address": c["shipper_address"][:250],
            "consignment_name_eng": (s.customer_name or "Customer")[:100],
            "consignment_email": "",
            "consignment_phone": pk_local_mobile(s.customer_phone),
            "consignment_address": s.address[:250],
            "special_instructions": s.items_text[:250] or "-",
        }
        data = self._post("bookPacket", fields, retries=0)  # never resend a booking automatically
        number = str(data.get("track_number") or "").strip()
        if not number:
            raise CourierError("Leopards accepted the request but sent no tracking number")
        return Booking(courier=self.NAME, tracking_no=number, mode=self.mode, courier_code=self.code,
                       label_url=data.get("slip_link") or None)

    def track(self, tracking_no) -> TrackResult:
        data = self._post("trackBookedPacket", {"track_numbers": tracking_no})
        packets = data.get("packet_list") or []
        packet = next((p for p in packets if isinstance(p, dict)), None)
        if not packet:
            raise CourierError("Leopards has no tracking for this number yet")
        raw = str(packet.get("booked_packet_status") or packet.get("status") or "").strip()
        detail = packet.get("Tracking Detail") or packet.get("tracking_detail") or []
        events = [(d.get("Activity_datetime") or d.get("datetime"), d.get("Status") or d.get("status"))
                  for d in detail if isinstance(d, dict)]
        return TrackResult(raw_status=raw, mapped=map_status_text(raw), events=events)

    def cancel(self, tracking_no) -> bool:
        self._post("cancelBookedPackets", {"cn_numbers": tracking_no}, retries=0)
        return True

    def label(self, tracking_no, label_url=None):
        """Leopards returns a slip link when booking; fake mode draws a stand-in PDF."""
        if self.mode == "fake":
            import replay
            return "pdf", replay.fake_pdf(f"Leopards slip {tracking_no} (fake mode)")
        return super().label(tracking_no, label_url)
