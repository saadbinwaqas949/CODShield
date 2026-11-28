"""PostEx (live courier) — NOT BUILT YET, on purpose.

What is verified (third-party mirror of the API, apis.io, read 2026-11-29; PostEx
publishes no public spec):
- base URL https://api.postex.pk/services/integration/api/order
- auth: merchant token from the PostEx dashboard in a `token` request header
- POST /v3/create-order (also v2, v1); GET /v1/track-order/{trackingNumber}

What is NOT known: the create-order request field names and the response field
that holds the tracking number. Guessing them could book wrong parcels with a
seller's money, so book() refuses until the fields come from PostEx's own
merchant documentation (docs/OWNER_TODO.md). The seller app does not offer
PostEx yet; sellers use the manual courier mode.
"""
from couriers import Booking, CourierError, Shipment

NAME = "PostEx"
MODE = "live"
BASE_URL = "https://api.postex.pk/services/integration/api/order"


def book(shipment: Shipment, courier_name=None, tracking_no=None) -> Booking:
    raise CourierError("PostEx booking is not available yet. Book with your courier and tap Ship.")


def tracking_url(tracking_no: str) -> str | None:
    return None
