"""Encrypt the secrets sellers give us for their own courier, payment and sheet accounts.

Fernet (AES + HMAC) with SECRETS_ENC_KEY, or PHONE_ENC_KEY when that is not set.
Decrypted secrets live only in memory for one request; they are never logged or
returned to the browser (mask() shows the last two characters at most).
"""
import json
import os

from cryptography.fernet import Fernet, InvalidToken


class SecretError(RuntimeError):
    pass


def _fernet():
    key = os.getenv("SECRETS_ENC_KEY") or os.getenv("PHONE_ENC_KEY")
    if not key:
        raise SecretError("SECRETS_ENC_KEY (or PHONE_ENC_KEY) must be set to store account keys")
    return Fernet(key.encode("ascii"))


def seal(values: dict) -> bytes:
    return _fernet().encrypt(json.dumps(values, separators=(",", ":")).encode("utf-8"))


def unseal(blob) -> dict:
    if not blob:
        return {}
    try:
        return json.loads(_fernet().decrypt(bytes(blob)).decode("utf-8"))
    except (InvalidToken, ValueError) as exc:
        raise SecretError("stored account keys could not be read (was the key changed?)") from exc


def mask(value) -> str:
    text = str(value or "")
    if not text:
        return ""
    return "••••" + (text[-2:] if len(text) > 6 else "")
