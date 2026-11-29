"""Safepay hosted checkout ("Express Checkout").

Sources, read 2026-11-29: Safepay's developer docs at safepay-docs.netlify.app
(build-your-integration/express-checkout, concepts/tracker, developers/webhooks/*) and
the official Node SDK github.com/getsafepay/node-core (src/Checkout.ts).
- Server calls carry the secret key in X-SFPY-MERCHANT-SECRET.
- POST /order/payments/v3/ {merchant_api_key, intent, mode, currency, amount in the lowest
  unit (paisa), metadata} -> data.tracker.token
- POST /client/passport/v1/token -> data (a short-lived "tbt" token)
- Checkout page: <host>/embedded/?environment=..&tracker=..&tbt=..&source=hosted
  &redirect_url=..&cancel_url=..&order_id=.. (hosts from Checkout.ts)
- The shopper comes back to redirect_url with ?tracker=...; the docs say not to trust the
  redirect but to call GET /reporter/api/v1/payments/{tracker} and check
  data.tracker.state == "TRACKER_ENDED".
- Webhooks: X-SFPY-SIGNATURE = hex HMAC-SHA512 with the endpoint's shared secret. The docs
  do not settle raw body vs re-serialised JSON; we check the raw body and, either way,
  confirm through the reporter call before marking anything paid.
Unverified: the "intent" value for PKR wallet payments (docs example uses CYBERSOURCE)
and whether the reporter reply carries the amount (checked when present).
"""
import hashlib
import hmac
from urllib.parse import urlencode

import httpclient
import replay
from payments import PaymentError, Result, Start, check_mode

API = {"sandbox": "https://sandbox.api.getsafepay.com", "live": "https://api.getsafepay.com"}
CHECKOUT = {"sandbox": "https://sandbox.api.getsafepay.com/embedded/", "live": "https://getsafepay.com/embedded/"}
_FAKE_PAID: set[str] = set()     # trackers "paid" on the fake checkout page (this process only)


def webhook_signature_ok(raw_body: bytes, signature: str, secret: str) -> bool:
    if not (raw_body and signature and secret):
        return False
    expected = hmac.new(secret.encode(), raw_body, hashlib.sha512).hexdigest()
    return hmac.compare_digest(expected, signature.strip().lower())


class Safepay:
    name = "safepay"

    def __init__(self, mode, creds, transport=None):
        check_mode(self.name, mode)
        self.mode = mode
        self.creds = creds or {}
        if mode != "fake":
            missing = [k for k in ("api_key", "secret_key") if not self.creds.get(k)]
            if missing:
                raise PaymentError("Safepay needs " + ", ".join(missing))
        self.transport = transport or (self._fake_transport() if mode == "fake" else None)

    def _fake_transport(self):
        import httpx
        base = replay.transport("safepay")

        def handler(request):
            # The reporter reply depends on what happened on the fake checkout page.
            if "/reporter/api/v1/payments/" in request.url.path:
                tracker = request.url.path.rstrip("/").rsplit("/", 1)[-1]
                name = "reporter_ended" if tracker in _FAKE_PAID else "reporter_started"
                fixture = next(f for f in replay.load("safepay/states") if f["_name"] == name)
                body = replay._fill(fixture["json"], tracker, "")
                body["data"]["tracker"]["token"] = tracker
                return httpx.Response(200, json=body)
            return base.handle_request(request)
        return httpx.MockTransport(handler)

    def _env(self):
        return "live" if self.mode == "live" else "sandbox"

    def _headers(self):
        return {"X-SFPY-MERCHANT-SECRET": self.creds.get("secret_key") or "fake-secret",
                "Content-Type": "application/json"}

    def _call(self, method, path, **kw):
        try:
            r = httpclient.call(method, API[self._env()] + path, transport=self.transport,
                                headers=self._headers(), **kw)
        except httpclient.IntegrationError as exc:
            raise PaymentError(f"Safepay: {exc}") from exc
        try:
            data = r.json()
        except ValueError:
            raise PaymentError(f"Safepay: unexpected reply (HTTP {r.status_code})")
        if r.status_code >= 400:
            raise PaymentError(f"Safepay refused it (HTTP {r.status_code})")
        return data

    def start(self, ref: str, amount_rs: int, description: str, return_url: str, cancel_url: str) -> Start:
        session = self._call("POST", "/order/payments/v3/", retries=0, json={
            "merchant_api_key": self.creds.get("api_key") or "fake-public-key",
            "intent": "CYBERSOURCE", "mode": "payment", "currency": "PKR",
            "amount": int(amount_rs) * 100, "metadata": {"order_id": ref, "description": description[:100]}})
        tracker = (((session or {}).get("data") or {}).get("tracker") or {}).get("token")
        if not tracker:
            raise PaymentError("Safepay did not start a payment")
        passport = self._call("POST", "/client/passport/v1/token", json={})
        tbt = (passport or {}).get("data")
        if not isinstance(tbt, str) or not tbt:
            raise PaymentError("Safepay did not give a checkout token")
        params = {"environment": "production" if self.mode == "live" else "sandbox", "tracker": tracker,
                  "tbt": tbt, "source": "hosted", "order_id": ref, "redirect_url": return_url,
                  "cancel_url": cancel_url}
        if self.mode == "fake":
            from config import public_base_url
            url = f"{public_base_url()}/pay/fake/safepay?{urlencode(params)}"
        else:
            url = CHECKOUT[self._env()] + "?" + urlencode(params)
        return Start(kind="redirect", url=url, provider_ref=tracker)

    def verify(self, tracker: str, expected_amount_rs: int | None = None) -> Result:
        if not tracker or len(tracker) > 80:
            return Result("failed", message="no payment reference")
        data = self._call("GET", f"/reporter/api/v1/payments/{tracker}")
        info = ((data or {}).get("data") or {}).get("tracker") or {}
        state = str(info.get("state") or "")
        amount = info.get("amount")
        if expected_amount_rs is not None and amount is not None and int(amount) != int(expected_amount_rs) * 100:
            return Result("failed", provider_ref=tracker, message="amount did not match")
        if state == "TRACKER_ENDED":
            return Result("paid", provider_ref=tracker)
        return Result("pending", provider_ref=tracker, message=state or "unknown state")

    # fake checkout page only
    def fake_pay(self, tracker: str):
        if self.mode != "fake":
            raise PaymentError("not a fake Safepay account")
        _FAKE_PAID.add(tracker)
