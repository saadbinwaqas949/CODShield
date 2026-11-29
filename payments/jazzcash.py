"""JazzCash hosted checkout ("Page Redirection"): an HTML form POSTed by the payer's browser.

Sources, 2026-11-29. JazzCash's own guide (Payment Gateway Integration Guide for Merchants
v4.2, sandbox.jazzcash.com.pk/SandboxDocumentation/...) refused every connection, so:
- Form URLs: community MCP server github.com/TehreemArbab/JazzCashMCP (src/config.ts):
  sandbox  https://sandbox.jazzcash.com.pk/CustomerPortal/transactionmanagement/merchantform/
  live     https://payments.jazzcash.com.pk/CustomerPortal/transactionmanagement/merchantform/
  defaults version "1.1", language "EN", currency "PKR".
- pp_SecureHash, as that project's README describes it: the integrity salt, then the
  values of every non-empty pp_/ppmpf_ field except pp_SecureHash, sorted by field name,
  joined with "&"; HMAC-SHA256 keyed with the integrity salt; hex. (We send upper-case
  hex and compare case-insensitively.)
- pp_ResponseCode "000" = success (both community projects).
Field formats not confirmed by an official source: pp_Amount in paisa (no decimals),
pp_TxnDateTime yyyyMMddHHmmss, pp_TxnType MWALLET. Live mode stays off until the owner
reads the official guide from the JazzCash merchant portal and makes one real payment.
"""
import hashlib
import hmac
from datetime import datetime, timedelta, timezone

from payments import PaymentError, Result, Start, check_mode

PK = timezone(timedelta(hours=5))
FORM_URL = {"sandbox": "https://sandbox.jazzcash.com.pk/CustomerPortal/transactionmanagement/merchantform/",
            "live": "https://payments.jazzcash.com.pk/CustomerPortal/transactionmanagement/merchantform/"}
FAKE_SALT = "fake-integrity-salt"
FAKE_MERCHANT = "FAKEMERCHANT"


def secure_hash(fields: dict, salt: str) -> str:
    keys = sorted(k for k in fields if (k.startswith("pp_") or k.startswith("ppmpf_"))
                  and k != "pp_SecureHash" and str(fields[k]) != "")
    message = "&".join([salt] + [str(fields[k]) for k in keys])
    return hmac.new(salt.encode(), message.encode(), hashlib.sha256).hexdigest().upper()


class JazzCash:
    name = "jazzcash"

    def __init__(self, mode, creds):
        check_mode(self.name, mode)
        self.mode = mode
        if mode == "fake":
            self.merchant_id, self.password, self.salt = FAKE_MERCHANT, "fake-password", FAKE_SALT
        else:
            missing = [k for k in ("merchant_id", "password", "integrity_salt") if not creds.get(k)]
            if missing:
                raise PaymentError("JazzCash needs " + ", ".join(missing))
            self.merchant_id, self.password, self.salt = creds["merchant_id"], creds["password"], creds["integrity_salt"]

    def form_url(self):
        if self.mode == "fake":
            from config import public_base_url
            return f"{public_base_url()}/pay/fake/jazzcash"
        return FORM_URL[self.mode]

    def start(self, ref: str, amount_rs: int, description: str, return_url: str, cancel_url: str = "") -> Start:
        now = datetime.now(PK)
        fields = {
            "pp_Version": "1.1", "pp_TxnType": "MWALLET", "pp_Language": "EN",
            "pp_MerchantID": self.merchant_id, "pp_SubMerchantID": "", "pp_Password": self.password,
            "pp_BankID": "", "pp_ProductID": "", "pp_TxnRefNo": ref,
            "pp_Amount": str(int(amount_rs) * 100), "pp_TxnCurrency": "PKR",
            "pp_TxnDateTime": now.strftime("%Y%m%d%H%M%S"), "pp_BillReference": ref[:20],
            "pp_Description": description[:100] or "Payment",
            "pp_TxnExpiryDateTime": (now + timedelta(hours=24)).strftime("%Y%m%d%H%M%S"),
            "pp_ReturnURL": return_url,
            "ppmpf_1": "", "ppmpf_2": "", "ppmpf_3": "", "ppmpf_4": "", "ppmpf_5": "",
        }
        fields["pp_SecureHash"] = secure_hash(fields, self.salt)
        return Start(kind="form", url=self.form_url(), fields=fields, provider_ref=ref)

    def verify_return(self, fields: dict, expected_ref: str, expected_amount_rs: int) -> Result:
        received = str(fields.get("pp_SecureHash", ""))
        if not received or not hmac.compare_digest(received.upper(), secure_hash(fields, self.salt)):
            return Result("failed", message="signature did not match")
        if fields.get("pp_TxnRefNo") != expected_ref:
            return Result("failed", message="reference did not match")
        if str(fields.get("pp_Amount")) != str(int(expected_amount_rs) * 100):
            return Result("failed", message="amount did not match")
        code = str(fields.get("pp_ResponseCode", ""))
        ref = str(fields.get("pp_RetreivalReferenceNo") or fields.get("pp_TxnRefNo") or "")
        if code == "000":
            return Result("paid", provider_ref=ref)
        return Result("failed", provider_ref=ref,
                      message=f"JazzCash code {code}: {str(fields.get('pp_ResponseMessage', ''))[:120]}")

    # Used only by the fake checkout page, to answer like JazzCash would.
    def fake_reply(self, request_fields: dict, pay: bool) -> dict:
        if self.mode != "fake":
            raise PaymentError("not a fake JazzCash account")
        if not hmac.compare_digest(str(request_fields.get("pp_SecureHash", "")).upper(),
                                   secure_hash(request_fields, self.salt)):
            raise PaymentError("the payment form was changed")
        reply = {k: request_fields.get(k, "") for k in ("pp_Version", "pp_TxnType", "pp_Language", "pp_MerchantID",
                                                         "pp_TxnRefNo", "pp_Amount", "pp_TxnCurrency",
                                                         "pp_TxnDateTime", "pp_BillReference")}
        reply.update({"pp_ResponseCode": "000" if pay else "199",
                      "pp_ResponseMessage": "Thank you for Using JazzCash, your transaction was successful."
                      if pay else "Transaction cancelled by the payer (fake mode)",
                      "pp_RetreivalReferenceNo": "FAKE" + request_fields.get("pp_TxnRefNo", "")[-8:]})
        reply["pp_SecureHash"] = secure_hash(reply, self.salt)
        return reply
