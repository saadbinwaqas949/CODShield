"""Sandbox courier: books instantly and returns a fake tracking number.

Nothing is sent anywhere. Delivery results come from the seller (tapping
Delivered / Returned) or from simulate_courier.py in demos."""
import hashlib

from couriers import Booking, Shipment

NAME = "Sandbox courier"
MODE = "sandbox"


def book(shipment: Shipment, courier_name=None, tracking_no=None) -> Booking:
    digest = hashlib.sha256(shipment.order_id.encode()).hexdigest()[:10].upper()
    return Booking(courier=NAME, tracking_no=f"SBX-{digest}", mode=MODE)


def tracking_url(tracking_no: str) -> str | None:
    return None
