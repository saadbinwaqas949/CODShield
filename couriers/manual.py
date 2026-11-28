"""Manual courier: the seller books the parcel with their own courier (portal, rider,
counter) and taps Ship. We store the courier name and tracking number they type, if any.
Nothing is sent to any courier."""
from couriers import Booking, Shipment

NAME = "Apna courier"
MODE = "manual"


def book(shipment: Shipment, courier_name=None, tracking_no=None) -> Booking:
    name = " ".join((courier_name or "").split())[:60] or NAME
    tracking = " ".join((tracking_no or "").split())[:60]
    return Booking(courier=name, tracking_no=tracking, mode=MODE)


def tracking_url(tracking_no: str) -> str | None:
    return None
