"""Settings read from the environment, with startup checks.

Values live in .env (never committed). Nothing here prints a secret.
"""
import os

from dotenv import load_dotenv

load_dotenv()

# Settings the app cannot run safely without.
REQUIRED = ("DATABASE_URL", "PHONE_ENC_KEY", "HASH_SALT")


class ConfigError(RuntimeError):
    pass


def hash_salt() -> str:
    """Secret used for every phone and address hash. No fallback: a public default
    would let anyone who reads the code reverse the hashes."""
    salt = os.getenv("HASH_SALT", "")
    if len(salt) < 16:
        raise ConfigError("HASH_SALT must be set to a random value of at least 16 characters")
    return salt


def missing_settings() -> list[str]:
    missing = [name for name in REQUIRED if not os.getenv(name)]
    if "HASH_SALT" not in missing:
        try:
            hash_salt()
        except ConfigError:
            missing.append("HASH_SALT (too short)")
    return missing


def check_startup() -> None:
    """Fail fast with the names (never the values) of missing settings."""
    missing = missing_settings()
    if missing:
        raise ConfigError("Missing settings in .env: " + ", ".join(missing))


def ai_enabled() -> bool:
    """Gemini runs only with a key and when AI_PROVIDER is not 'fake'."""
    provider = os.getenv("AI_PROVIDER", "").strip().lower()
    if provider == "fake":
        return False
    return bool(os.getenv("GEMINI_API_KEY"))


def public_base_url() -> str:
    """Address used in shop and confirmation links. On Render it defaults to the
    service's own onrender.com address (RENDER_EXTERNAL_URL, set by Render)."""
    return (os.getenv("PUBLIC_BASE_URL") or os.getenv("RENDER_EXTERNAL_URL")
            or "http://127.0.0.1:8000").rstrip("/")


def admin_token() -> str:
    return os.getenv("ADMIN_ACCESS_TOKEN", "")
