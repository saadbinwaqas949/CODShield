"""Courier adapters behind one interface.

Booking modes (sellers.courier):
- manual (default): the seller books with their own courier and may type the courier
  and tracking number. If they have that courier's API account saved, we still track it.
- sandbox: instant fake tracking number; contacts no one (tests, demos).
- API couriers: tcs, leopards, postex, trax, mnp. They use the seller's own courier
  account (seller_integrations, kind 'courier') in one of three modes:
    fake     recorded responses from fixtures/<courier>/, no network (default)
    sandbox  the courier's own test server, where one is published
    live     the real courier. Refused unless the courier is listed in COURIERS_LIVE,
             which the owner sets only after one real parcel went through
             (docs/HONESTY.md, docs/OWNER_TODO.md).

Each adapter's SPEC says where its endpoints and field names come from and what is
still unverified. Courier statuses map to our outcomes (delivered / returned /
refused) as documented in docs/STATUS_MAP.md; anything else keeps the order
"dispatched".
"""
import os
import re
from dataclasses import dataclass, field

import httpclient
import replay


@dataclass
class Shipment:
    order_id: str
    seller_name: str
    customer_name: str
    customer_phone: str          # +92... ; passed to the courier only, never logged
    address: str
    city: str | None
    cod_amount: float            # 0 for prepaid orders
    items_text: str
    reference: str = ""          # our short order reference, shown on the label
    items: list = field(default_factory=list)   # [{"name", "qty", "unit_price"}]


@dataclass
class Booking:
    courier: str
    tracking_no: str
    mode: str                    # "manual", "sandbox", "fake", "live"
    courier_code: str | None = None   # set when we can track it through an API
    label_url: str | None = None


@dataclass
class TrackResult:
    raw_status: str              # the courier's own words, shown to the seller
    mapped: str | None           # delivered / returned / refused, or None while moving
    events: list = field(default_factory=list)   # [(when, text)] newest first


class CourierError(RuntimeError):
    """Booking or tracking failed; the message is safe to show (no customer data)."""


API_COURIERS = ("tcs", "leopards", "postex", "trax", "mnp")
NAMES = {"tcs": "TCS", "leopards": "Leopards", "postex": "PostEx", "trax": "Trax", "mnp": "M&P",
         "manual": "Apna courier", "sandbox": "Sandbox courier"}


def live_enabled() -> set[str]:
    return {c.strip().lower() for c in os.getenv("COURIERS_LIVE", "").split(",") if c.strip()}


def code_for_name(name: str | None) -> str | None:
    """Map a courier name the seller typed ("TCS", "Leopards Courier", "M & P") to an adapter code."""
    text = re.sub(r"[^a-z&]", "", (name or "").lower())
    if not text:
        return None
    if text.startswith("tcs"):
        return "tcs"
    if text.startswith("leopard"):
        return "leopards"
    if text.startswith("postex"):
        return "postex"
    if text.startswith("trax") or text.startswith("sonic"):
        return "trax"
    if text in ("m&p", "mp", "mnp") or text.startswith("m&p") or text.startswith("mullerphipps") or text.startswith("mulphilog"):
        return "mnp"
    return None


# ---------- status words -> our outcomes ----------
_FINAL_RETURN = ("returned to shipper", "return to shipper", "returned to origin", "return to origin",
                 "delivered to shipper", "return delivered", "returned to sender", "rto delivered")
_RETURN_MOVING = ("being return", "return in process", "return in progress", "returning", "return requested")


def map_status_text(raw: str | None) -> str | None:
    """Conservative mapping from a courier's status words. Only final states map;
    'out for delivery' or 'being returned' keep the order dispatched."""
    text = " ".join((raw or "").lower().split())
    if not text:
        return None
    if any(p in text for p in _FINAL_RETURN):
        return "returned"
    if any(p in text for p in _RETURN_MOVING):
        return None
    if "refus" in text:
        return "refused"
    if text in ("returned", "return"):
        return "returned"
    if re.fullmatch(r"(shipment )?delivered( to consignee)?( successfully)?\.?", text) or text.startswith("delivered on"):
        return "delivered"
    return None


def pk_local_mobile(phone: str) -> str:
    """+923001234567 -> 03001234567 (the 11-digit form couriers ask for)."""
    digits = re.sub(r"\D", "", phone or "")
    if digits.startswith("92") and len(digits) == 12:
        return "0" + digits[2:]
    return digits


class ApiCourier:
    """Base for API couriers. Subclasses set code, NAME, BASE, SPEC and the methods."""
    code = ""
    NAME = ""
    BASE: dict = {}              # {"sandbox": url, "live": url}; a missing key means no such server
    SPEC: dict = {}
    SECRET_FIELDS: tuple = ()
    CONFIG_FIELDS: tuple = ()
    REQUIRED_CONFIG: tuple = ()
    CAN_BOOK = True
    CAN_CANCEL = True
    CAN_LABEL = True
    FAKE_DIGITS = 11

    def __init__(self, mode="fake", config=None, secrets=None, transport=None):
        if mode not in ("fake", "sandbox", "live"):
            raise CourierError(f"{self.NAME}: unknown mode")
        if mode == "live" and self.code not in live_enabled():
            raise CourierError(f"{self.NAME} live mode is not switched on yet (it needs one real test parcel first).")
        self.mode = mode
        self.config = config or {}
        self.secrets = secrets or {}
        self.transport = transport or (replay.transport(self.code, digits=self.FAKE_DIGITS) if mode == "fake" else None)

    # where requests go
    @property
    def base(self) -> str:
        if self.config.get("base_url") and self.mode != "fake":
            return self.config["base_url"].rstrip("/")
        key = "live" if self.mode == "live" else "sandbox"
        url = self.BASE.get(key) or (self.BASE.get("live") if self.mode == "fake" else None)
        if not url:
            raise CourierError(f"{self.NAME} has no published {key} server address yet.")
        return url.rstrip("/")

    def _http(self, method, path, **kwargs):
        try:
            return httpclient.call(method, f"{self.base}/{path.lstrip('/')}", transport=self.transport, **kwargs)
        except httpclient.IntegrationError as exc:
            raise CourierError(f"{self.NAME}: {exc}") from exc

    def _json(self, response, what):
        try:
            return httpclient.json_body(response, f"{self.NAME} {what}")
        except httpclient.IntegrationError as exc:
            raise CourierError(str(exc)) from exc

    def need(self, *keys, secret=False):
        source = self.secrets if secret else self.config
        missing = [k for k in keys if not str(source.get(k) or "").strip()]
        if missing:
            raise CourierError(f"{self.NAME}: missing {', '.join(missing)} in Settings")

    # the interface
    def check(self):
        """A cheap call that proves the account details work."""
        raise NotImplementedError

    def book(self, shipment: Shipment) -> Booking:
        raise CourierError(f"{self.NAME} booking through the app is not available yet. "
                           "Book in the courier's portal and type the tracking number.")

    def track(self, tracking_no: str) -> TrackResult:
        raise NotImplementedError

    def cancel(self, tracking_no: str) -> bool:
        raise CourierError(f"{self.NAME} cancel through the app is not available.")

    def label(self, tracking_no: str, label_url: str | None = None):
        """Returns ("url", url) or ("pdf", bytes)."""
        if label_url:
            return "url", label_url
        raise CourierError(f"{self.NAME} labels through the app are not available.")


def adapter_class(code):
    if code == "tcs":
        from couriers.tcs import TCS
        return TCS
    if code == "leopards":
        from couriers.leopards import Leopards
        return Leopards
    if code == "postex":
        from couriers.postex import PostEx
        return PostEx
    if code == "trax":
        from couriers.trax import Trax
        return Trax
    if code == "mnp":
        from couriers.mnp import MnP
        return MnP
    raise CourierError("unknown courier")


def load_account(cur, seller_id, code):
    """(mode, config, secrets) for the seller's saved account with this courier, or None."""
    import secretbox
    cur.execute("select mode,config,secret_enc from seller_integrations "
                "where seller_id=%s and kind='courier' and provider=%s", (seller_id, code))
    row = cur.fetchone()
    if not row:
        return None
    mode, config, blob = row
    try:
        secrets = secretbox.unseal(blob)
    except secretbox.SecretError as exc:
        raise CourierError(str(exc)) from exc
    return mode, (config if isinstance(config, dict) else {}), secrets


def api_adapter(cur, seller_id, code, transport=None) -> ApiCourier:
    account = load_account(cur, seller_id, code)
    cls = adapter_class(code)
    if not account:
        raise CourierError(f"Add your {cls.NAME} account in Settings first.")
    mode, config, secrets = account
    return cls(mode=mode, config=config, secrets=secrets, transport=transport)


class _ApiBooking:
    """Wraps an API courier so ship_order can call book() like the simple adapters."""

    def __init__(self, adapter: ApiCourier):
        self.adapter = adapter

    def book(self, shipment, courier_name=None, tracking_no=None) -> Booking:
        if not self.adapter.CAN_BOOK:
            raise CourierError(f"{self.adapter.NAME} booking through the app is not available yet. "
                               "Book in the courier's portal and type the tracking number.")
        return self.adapter.book(shipment)


def get(name: str | None):
    """The simple adapters (manual, sandbox). COURIER_PROVIDER forces one everywhere."""
    forced = os.getenv("COURIER_PROVIDER", "").strip().lower()
    choice = forced or (name or "manual")
    if choice == "sandbox":
        from couriers import sandbox
        return sandbox
    from couriers import manual
    return manual


def for_shipping(cur, seller_id, setting):
    """The adapter that books a seller's parcel, from their courier setting."""
    forced = os.getenv("COURIER_PROVIDER", "").strip().lower()
    if forced in ("sandbox", "manual"):
        return get(forced)
    if setting in API_COURIERS:
        return _ApiBooking(api_adapter(cur, seller_id, setting))
    return get(setting)
