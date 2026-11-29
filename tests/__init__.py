"""Test settings. Set before any app module loads .env, so tests never reach the
live database, Gemini, couriers or Twilio (load_dotenv does not override these)."""
import os

from cryptography.fernet import Fernet

os.environ["DATABASE_URL"] = "postgresql://tests-must-not-use-this@127.0.0.1:1/none"
os.environ["HASH_SALT"] = "test-salt-for-unit-tests-only"
os.environ["PHONE_ENC_KEY"] = Fernet.generate_key().decode()
os.environ["AI_PROVIDER"] = "fake"
os.environ["CALL_PROVIDER"] = "fake"
os.environ["COURIER_PROVIDER"] = "sandbox"
os.environ["GEMINI_API_KEY"] = ""
os.environ["ADMIN_ACCESS_TOKEN"] = "test-admin-token"
os.environ["PUBLIC_BASE_URL"] = "http://testserver"
# Integrations: fake modes everywhere, nothing live, no waiting between retries.
os.environ["HTTP_RETRY_BACKOFF"] = "0"
for name in ("COURIERS_LIVE", "PAYMENTS_LIVE", "SMS_MODE", "SHEETS_MODE", "BILL_PAYMENTS", "BILL_PAY_TO",
             "JAZZCASH_MODE", "SAFEPAY_MODE", "GOOGLE_SERVICE_ACCOUNT_JSON", "SENDPK_API_KEY", "SECRETS_ENC_KEY"):
    os.environ[name] = ""
for name in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER",
             "POSTEX_API_TOKEN", "STAFF_ACCESS_TOKEN", "STAFF_SELLER_ID", "FAKE_CALL_OUTCOME"):
    os.environ[name] = ""
