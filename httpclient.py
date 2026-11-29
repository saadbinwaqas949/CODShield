"""Outbound HTTP for every integration (couriers, payments, SMS, Google Sheets).

- Timeouts on every call; a few retries on network errors, 429 and 5xx (never on
  other 4xx: a rejected booking must not be sent twice).
- A transport can be passed in: fake mode and tests use replay.transport(), which
  answers from recorded responses in fixtures/ without touching the network.
- Nothing here logs request or response bodies: they hold customer data and keys.
"""
import os
import time

import httpx

RETRY_STATUS = {429, 500, 502, 503, 504}


class IntegrationError(RuntimeError):
    """A call to an outside service failed. The message is safe to show a seller
    (no customer data, no keys)."""

    def __init__(self, message, retryable=False, status=None):
        super().__init__(message)
        self.retryable = retryable
        self.status = status


def _backoff(attempt):
    base = float(os.getenv("HTTP_RETRY_BACKOFF") or "0.6")
    return base * (3 ** attempt)


def call(method, url, *, transport=None, headers=None, params=None, json=None, data=None,
         timeout=20.0, retries=2):
    """One HTTP call with retries. Returns the httpx.Response (any status)."""
    last = None
    for attempt in range(retries + 1):
        try:
            with httpx.Client(transport=transport, timeout=timeout, follow_redirects=False,
                              trust_env=transport is None) as client:
                response = client.request(method, url, headers=headers, params=params, json=json, data=data)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last = IntegrationError(f"network problem ({type(exc).__name__})", retryable=True)
            if attempt < retries:
                time.sleep(_backoff(attempt))
                continue
            raise last
        if response.status_code in RETRY_STATUS and attempt < retries:
            time.sleep(_backoff(attempt))
            continue
        return response
    raise last or IntegrationError("no response")


def json_body(response, what):
    """Parse a JSON response or fail with a short, safe message."""
    try:
        return response.json()
    except ValueError:
        raise IntegrationError(f"{what}: unexpected reply (HTTP {response.status_code})",
                               retryable=response.status_code >= 500, status=response.status_code)
