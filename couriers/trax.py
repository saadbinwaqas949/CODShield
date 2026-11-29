"""Trax (Sonic) Pakistan API.

Trax's "API Document - SONIC Version 2.0" exists only as an upload we could not read.
Facts used, read 2026-11-29:
- Its Scribd description: Live https://sonic.pk, Testing https://app.sonic.pk, an API key
  per account.
- github.com/scientist444/battery-hub PR #15 ("Align Trax integration with the official
  Sonic API v2 document"): Authorization header = the raw API key; POST /shipment/book
  with its field list; GET /shipment/track?tracking_number=&type=0 ->
  details.tracking_history[] {status, status_reason, timestamp}; GET
  /shipment/air_waybill?tracking_number=&type=1 (PDF). Booking replies use
  "tracking_number" (the document's sample spells it "tracking number").

Booking needs Trax city ids, and the cities endpoint's path was not in what we read, so
booking stays off: sellers book in the Trax portal, type the tracking number, and we
track it and fetch the airway bill.
"""
from couriers import ApiCourier, CourierError, TrackResult, map_status_text


class Trax(ApiCourier):
    code = "trax"
    NAME = "Trax"
    BASE = {"sandbox": "https://app.sonic.pk/api", "live": "https://sonic.pk/api"}
    SECRET_FIELDS = ("api_key",)
    CONFIG_FIELDS = ()
    CAN_BOOK = False
    CAN_CANCEL = False
    FAKE_DIGITS = 12
    SPEC = {
        "source": "battery-hub PR #15 (community code aligned to Trax's Sonic API v2.0 document) + the "
                  "document's public description; 2026-11-29",
        "verified_from_docs": [],
        "from_community_code": ["Authorization header", "track and air_waybill paths and parameters",
                                "tracking reply fields"],
        "unverified": ["Booking (cities endpoint unknown) is not offered.",
                       "Trax status words; only final words change the order."],
    }

    def _headers(self):
        self.need("api_key", secret=True)
        return {"Authorization": self.secrets["api_key"], "Accept": "application/json"}

    def check(self):
        r = self._http("GET", "shipment/track", headers=self._headers(), params={"tracking_number": "0", "type": 0})
        if r.status_code in (401, 403):
            raise CourierError("Trax: the API key was not accepted")
        return True

    def track(self, tracking_no) -> TrackResult:
        r = self._http("GET", "shipment/track", headers=self._headers(),
                       params={"tracking_number": tracking_no, "type": 0})
        data = self._json(r, "tracking") or {}
        history = ((data.get("details") or {}).get("tracking_history")) or []
        rows = [h for h in history if isinstance(h, dict) and h.get("status")]
        if not rows:
            raise CourierError(f"Trax has no tracking for this number yet ({str(data.get('message') or r.status_code)[:120]})")
        rows.sort(key=lambda h: h.get("timestamp") or 0, reverse=True)
        raw = str(rows[0]["status"]).strip()
        events = [(h.get("timestamp"), h.get("status")) for h in rows]
        return TrackResult(raw_status=raw, mapped=map_status_text(raw), events=events)

    def label(self, tracking_no, label_url=None):
        r = self._http("GET", "shipment/air_waybill", headers=self._headers(),
                       params={"tracking_number": tracking_no, "type": 1})
        if r.headers.get("content-type", "").startswith("application/pdf"):
            return "pdf", r.content
        raise CourierError(f"Trax airway bill: HTTP {r.status_code}")
