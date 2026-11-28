"""Shared FastAPI helpers: one database connection per request, and a small
in-memory rate limiter (per process; enough for one web instance)."""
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
    forwarded = request.headers.get("x-forwarded-for", "")
    return (forwarded.split(",")[0].strip() if forwarded else "") or \
        (request.client.host if request.client else "unknown")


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
