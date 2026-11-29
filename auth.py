"""Seller sign-up and sign-in: phone number + PIN, session cookie.

PINs are stored as scrypt hashes. Five wrong PINs lock the account for 15 minutes.
Sessions are random tokens; the database keeps only their SHA-256.
"""
import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import Cookie, Depends, HTTPException, Request

from config import public_base_url
from deps import get_db

SESSION_COOKIE = "cs_session"
SESSION_DAYS = 60
MAX_FAILED_LOGINS = 5
LOCK_MINUTES = 15
_SCRYPT = dict(n=2 ** 14, r=8, p=1, dklen=32)


def valid_pin(pin: str) -> bool:
    return bool(re.fullmatch(r"\d{4,8}", pin or ""))


def hash_pin(pin: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(pin.encode(), salt=salt, **_SCRYPT)
    return f"scrypt${salt.hex()}${digest.hex()}"


def check_pin(pin: str, stored: str | None) -> bool:
    try:
        scheme, salt_hex, digest_hex = (stored or "").split("$")
    except ValueError:
        return False
    if scheme != "scrypt":
        return False
    digest = hashlib.scrypt((pin or "").encode(), salt=bytes.fromhex(salt_hex), **_SCRYPT)
    return hmac.compare_digest(digest.hex(), digest_hex)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(cur, seller_id) -> str:
    token = secrets.token_urlsafe(32)
    cur.execute(
        "insert into seller_sessions (seller_id,token_hash,expires_at) values (%s,%s,%s)",
        (seller_id, _token_hash(token), datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)),
    )
    return token


def end_session(cur, token: str) -> None:
    cur.execute("delete from seller_sessions where token_hash=%s", (_token_hash(token),))


def seller_for_token(cur, token: str | None):
    if not token or len(token) > 100:
        return None
    cur.execute(
        "select s.id from seller_sessions ss join sellers s on s.id=ss.seller_id "
        "where ss.token_hash=%s and ss.expires_at > now()", (_token_hash(token),),
    )
    row = cur.fetchone()
    return row[0] if row else None


def login_allowed(locked_until) -> bool:
    return locked_until is None or locked_until <= datetime.now(timezone.utc)


def record_failed_login(cur, seller_id) -> None:
    cur.execute(
        "update sellers set failed_logins=failed_logins+1, "
        "locked_until=case when failed_logins+1 >= %s then now() + (%s * interval '1 minute') "
        "else locked_until end where id=%s",
        (MAX_FAILED_LOGINS, LOCK_MINUTES, seller_id),
    )


def record_good_login(cur, seller_id) -> None:
    cur.execute("update sellers set failed_logins=0, locked_until=null, last_seen_at=now() "
                "where id=%s", (seller_id,))


def set_cookie(response, token: str, request: Request) -> None:
    secure = (request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
              or public_base_url().startswith("https://"))
    response.set_cookie(SESSION_COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True,
                        samesite="lax", secure=secure, path="/")


def current_seller(cs_session: str | None = Cookie(default=None), conn=Depends(get_db)):
    """FastAPI dependency: the signed-in seller's id, or 401.
    Shares the request's database connection (FastAPI caches get_db per request)."""
    cur = conn.cursor()
    try:
        seller_id = seller_for_token(cur, cs_session)
        if seller_id:
            cur.execute("update sellers set last_seen_at=now() where id=%s "
                        "and (last_seen_at is null or last_seen_at < now() - interval '5 minutes')",
                        (seller_id,))
            conn.commit()
    finally:
        cur.close()
    if not seller_id:
        raise HTTPException(status_code=401, detail="sign_in_required")
    return seller_id


SellerId = Depends(current_seller)
