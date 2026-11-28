"""Courier adapters behind one interface.

book(shipment, courier_name=None, tracking_no=None) -> Booking.
- manual (default for sellers): the seller books with their own courier and may type
  the tracking number; we contact no one.
- sandbox (tests and demos): instant fake tracking number; contacts no one.
- postex: live API adapter, see docs/HONESTY.md for its test status.
"""
import os
from dataclasses import dataclass


@dataclass
class Shipment:
    order_id: str
    seller_name: str
    customer_name: str
    customer_phone: str          # +92... ; passed to the courier only, never logged
    address: str
    city: str | None
    cod_amount: float
    items_text: str


@dataclass
class Booking:
    courier: str
    tracking_no: str
    mode: str                    # "manual", "sandbox" or "live"


class CourierError(RuntimeError):
    """Booking failed; the message is safe to show (no customer data)."""


def get(name: str | None):
    """Return the adapter module for a seller's courier setting.

    COURIER_PROVIDER in the environment forces one adapter everywhere
    (sandbox for tests, demos and staging)."""
    forced = os.getenv("COURIER_PROVIDER", "").strip().lower()
    choice = forced or (name or "manual")
    if choice == "postex":
        from couriers import postex
        return postex
    if choice == "sandbox":
        from couriers import sandbox
        return sandbox
    from couriers import manual
    return manual
