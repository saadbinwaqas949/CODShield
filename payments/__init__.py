"""Hosted-checkout payment adapters: the payer is sent to the provider's own page.

Used twice:
- bill payments: a seller pays us their CODShield bill (our merchant account, env vars);
- prepaid orders: a customer pays the seller in advance (the seller's own merchant keys).

Modes:
  fake     our own stand-in checkout page (/pay/fake/...), recorded replies, no money moves
  sandbox  the provider's test server with test credentials, no real money
  live     real money; refused unless the provider is listed in PAYMENTS_LIVE, which
           the owner sets after one real payment and refund (docs/OWNER_TODO.md)

Only a live payment counts as money received (a bill marked paid, an order shipped with
nothing to collect). Fake and sandbox payments are shown as test payments.
"""
import os
from dataclasses import dataclass, field


class PaymentError(RuntimeError):
    """Safe to show (no keys, no customer data)."""


@dataclass
class Start:
    kind: str                       # "redirect" or "form"
    url: str
    fields: dict = field(default_factory=dict)
    provider_ref: str | None = None


@dataclass
class Result:
    status: str                     # "paid", "failed" or "pending"
    provider_ref: str | None = None
    message: str = ""


MODES = ("fake", "sandbox", "live")


def live_enabled() -> set[str]:
    return {p.strip().lower() for p in os.getenv("PAYMENTS_LIVE", "").split(",") if p.strip()}


def check_mode(provider, mode):
    if mode not in MODES:
        raise PaymentError(f"{provider}: unknown mode")
    if mode == "live" and provider not in live_enabled():
        raise PaymentError(f"{provider} live payments are not switched on yet.")


def counts_as_money(mode, method) -> bool:
    """Real money moved: a live hosted payment, or a manual transfer someone checked."""
    return mode == "live" or method == "manual"


def adapter(provider, mode, creds, transport=None):
    if provider == "jazzcash":
        from payments.jazzcash import JazzCash
        return JazzCash(mode, creds)
    if provider == "safepay":
        from payments.safepay import Safepay
        return Safepay(mode, creds, transport=transport)
    raise PaymentError("unknown payment provider")


def owner_adapter(provider, transport=None):
    """Our own merchant account (bill payments), from the environment."""
    if provider == "jazzcash":
        mode = os.getenv("JAZZCASH_MODE", "").strip().lower()
        creds = {"merchant_id": os.getenv("JAZZCASH_MERCHANT_ID", ""), "password": os.getenv("JAZZCASH_PASSWORD", ""),
                 "integrity_salt": os.getenv("JAZZCASH_INTEGRITY_SALT", "")}
    elif provider == "safepay":
        mode = os.getenv("SAFEPAY_MODE", "").strip().lower()
        creds = {"api_key": os.getenv("SAFEPAY_API_KEY", ""), "secret_key": os.getenv("SAFEPAY_SECRET_KEY", ""),
                 "webhook_secret": os.getenv("SAFEPAY_WEBHOOK_SECRET", "")}
    else:
        raise PaymentError("unknown payment provider")
    if not mode:
        raise PaymentError(f"{provider} is not set up")
    return adapter(provider, mode, creds, transport=transport)
