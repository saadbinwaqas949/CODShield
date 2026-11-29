"""Shared FastAPI helpers: one database connection per request, and a small
in-memory rate limiter (per process; enough for one web instance)."""
import os
from collections import defaultdict, deque
from threading import Lock
from time import monotonic
from typing import Iterator

from fastapi import HTTPException, Request

import db


def get_db() -> Iterator:
    conn = db.connect()
    try:
        yield conn
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


_hits: dict[str, deque] = defaultdict(deque)
_lock = Lock()


def client_ip(request: Request) -> str:
    """The caller's address, for rate limits.

    Each proxy in front of the app appends the address it saw to X-Forwarded-For,
    so only the last TRUSTED_PROXY_HOPS entries were written by proxies; anything
    to their left came from the caller and can be made up. With one proxy
    (Render's load balancer, the default) the last entry is the real caller.
    Check after a deploy with /api/admin/request-check (docs/RUNBOOK.md)."""
    try:
        hops = max(1, int(os.getenv("TRUSTED_PROXY_HOPS", "1")))
    except ValueError:
        hops = 1
    entries = [e.strip() for e in request.headers.get("x-forwarded-for", "").split(",") if e.strip()]
    if entries:
        return entries[-hops] if len(entries) >= hops else entries[0]
    return request.client.host if request.client else "unknown"


def rate_limit(key: str, limit: int, window_seconds: int) -> None:
    """Raise 429 when `key` was seen `limit` times within the window."""
    now = monotonic()
    with _lock:
        hits = _hits[key]
        while hits and now - hits[0] >= window_seconds:
            hits.popleft()
        if len(hits) >= limit:
            raise HTTPException(status_code=429, detail="too_many_requests")
        hits.append(now)
        if len(_hits) > 20000:
            for k in [k for k, v in _hits.items() if not v or now - v[-1] >= 3600]:
                _hits.pop(k, None)


def reset_rate_limits() -> None:
    with _lock:
        _hits.clear()
