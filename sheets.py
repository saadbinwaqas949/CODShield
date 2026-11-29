"""Google Sheets two-way sync for a seller's products and orders.

How a seller connects: they make a Google Sheet with two tabs named "Products" and
"Orders", share it (Editor) with our service account's email shown in Settings, and
paste the sheet link. "Sync now" then merges both ways (sync_rows.py has the rules).

Google API facts, from Google's docs (read 2026-11-29):
- Service account sign-in: an RS256 JWT {iss, scope, aud=https://oauth2.googleapis.com/token,
  iat, exp <= iat + 1 hour} POSTed URL-encoded to https://oauth2.googleapis.com/token with
  grant_type=urn:ietf:params:oauth:grant-type:jwt-bearer and assertion=<jwt>; the reply has
  access_token, token_type Bearer, expires_in.
- GET  https://sheets.googleapis.com/v4/spreadsheets/{id}/values/{range}  -> ValueRange
- PUT  .../values/{range}?valueInputOption=RAW  with a ValueRange body
- POST .../values/{range}:clear  (empty body)
- Scope https://www.googleapis.com/auth/spreadsheets
Modes: SHEETS_MODE=fake (default; an in-memory sheet behind recorded replies) or live
(needs GOOGLE_SERVICE_ACCOUNT_JSON: the key file's path or its JSON text).

Merge rule per product row: if only the sheet changed a cell since the last sync, the
sheet wins; if only the app changed it, the app wins; if both changed, the app wins and
the conflict is reported. Orders: see sync_rows.plan_orders.
"""
import base64
import json
import os
import re
import time
from urllib.parse import quote

import httpx

import httpclient
import sync_rows

TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://sheets.googleapis.com/v4/spreadsheets"
SCOPE = "https://www.googleapis.com/auth/spreadsheets"
_FAKE_BOOK: dict[str, dict[str, list]] = {}      # spreadsheet id -> tab -> rows (fake mode)


class SheetsError(RuntimeError):
    pass


def mode() -> str:
    return "live" if os.getenv("SHEETS_MODE", "fake").strip().lower() == "live" else "fake"


def spreadsheet_id(url_or_id: str) -> str:
    text = (url_or_id or "").strip()
    m = re.search(r"/spreadsheets/d/([A-Za-z0-9_-]{20,})", text)
    sid = m.group(1) if m else text
    if not re.fullmatch(r"[A-Za-z0-9_-]{20,100}", sid):
        raise SheetsError("That does not look like a Google Sheet link.")
    return sid


def _service_account():
    raw = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
    if not raw:
        raise SheetsError("Google Sheets is not set up (GOOGLE_SERVICE_ACCOUNT_JSON).")
    try:
        text = raw if raw.startswith("{") else open(raw, encoding="utf-8").read()
        info = json.loads(text)
        return info["client_email"], info["private_key"]
    except (OSError, ValueError, KeyError) as exc:
        raise SheetsError("The Google service account key could not be read.") from exc


def service_email() -> str | None:
    if mode() == "fake":
        return "codshield-sync@fake-project.iam.gserviceaccount.com"
    try:
        return _service_account()[0]
    except SheetsError:
        return None


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def make_jwt(email, private_key_pem, now=None):
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    now = int(now or time.time())
    header = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode())
    claims = _b64(json.dumps({"iss": email, "scope": SCOPE, "aud": TOKEN_URL, "iat": now, "exp": now + 3600},
                             separators=(",", ":")).encode())
    key = serialization.load_pem_private_key(private_key_pem.encode(), password=None)
    signature = key.sign(f"{header}.{claims}".encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{header}.{claims}.{_b64(signature)}"


def fake_transport():
    """Fake Google: recorded token reply, plus an in-memory sheet for values calls."""
    def handler(request: httpx.Request):
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "fake-google-token", "expires_in": 3599,
                                             "token_type": "Bearer"})
        m = re.match(r"/v4/spreadsheets/([^/]+)/values/(.+?)(:clear)?$", request.url.path)
        if not m:
            return httpx.Response(404, json={"error": {"message": "not found"}})
        sid, rng, clear = m.group(1), m.group(2), m.group(3)
        tab = rng.split("!")[0].strip("'")
        book = _FAKE_BOOK.setdefault(sid, {"Products": [], "Orders": []})
        if tab not in book:
            return httpx.Response(400, json={"error": {"message": f"Unable to parse range: {rng}"}})
        if clear:
            book[tab] = []
            return httpx.Response(200, json={"spreadsheetId": sid, "clearedRange": rng})
        if request.method == "PUT":
            book[tab] = json.loads(request.content)["values"]
            return httpx.Response(200, json={"spreadsheetId": sid, "updatedRange": rng})
        return httpx.Response(200, json={"range": rng, "majorDimension": "ROWS", "values": book[tab]}
                              if book[tab] else {"range": rng, "majorDimension": "ROWS"})
    return httpx.MockTransport(handler)


class Sheets:
    def __init__(self, transport=None):
        self.mode = mode()
        self.transport = transport or (fake_transport() if self.mode == "fake" else None)
        self._token = None

    def token(self):
        if self._token and self._token[1] > time.time() + 60:
            return self._token[0]
        if self.mode == "fake":
            assertion = "fake.jwt.assertion"
        else:
            email, key = _service_account()
            assertion = make_jwt(email, key)
        r = httpclient.call("POST", TOKEN_URL, transport=self.transport, data={
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": assertion})
        data = httpclient.json_body(r, "Google sign-in")
        if r.status_code != 200 or not data.get("access_token"):
            raise SheetsError("Google did not accept our service account.")
        self._token = (data["access_token"], time.time() + int(data.get("expires_in", 3600)))
        return self._token[0]

    def _call(self, method, sid, rng, **kw):
        url = f"{API}/{sid}/values/{quote(rng, safe='!:')}"
        try:
            r = httpclient.call(method, url, transport=self.transport,
                                headers={"Authorization": f"Bearer {self.token()}"}, **kw)
        except httpclient.IntegrationError as exc:
            raise SheetsError(f"Google Sheets: {exc}") from exc
        if r.status_code in (403, 404):
            raise SheetsError("We can't open that sheet. Share it with our email as Editor.")
        if r.status_code == 400:
            raise SheetsError("The sheet needs two tabs named Products and Orders.")
        if r.status_code >= 300:
            raise SheetsError(f"Google Sheets refused it (HTTP {r.status_code}).")
        return httpclient.json_body(r, "Google Sheets")

    def read(self, sid, tab):
        return self._call("GET", sid, f"{tab}!A1:Z{sync_rows.MAX_ROWS + 1}").get("values", [])

    def write(self, sid, tab, rows):
        self._call("POST", sid, f"{tab}!A1:Z{sync_rows.MAX_ROWS + 1}:clear", retries=1)
        body = {"range": f"{tab}!A1", "majorDimension": "ROWS", "values": rows}
        self._call("PUT", sid, f"{tab}!A1", params={"valueInputOption": "RAW"}, json=body, retries=1)


# ---------- the sync ----------
FIELDS = ("name", "name_ur", "price", "stock", "active")


def _snapshot(cur, seller_id, target):
    cur.execute("select key,data from sync_snapshots where seller_id=%s and target=%s", (seller_id, target))
    return {k: (v if isinstance(v, dict) else json.loads(v)) for k, v in cur.fetchall()}


def _save_snapshot(cur, seller_id, target, rows, key):
    cur.execute("delete from sync_snapshots where seller_id=%s and target=%s", (seller_id, target))
    for row in rows:
        cur.execute("insert into sync_snapshots (seller_id,target,key,data) values (%s,%s,%s,%s)",
                    (seller_id, target, row[key], json.dumps(row)))


def _norm(row):
    return {k: str(row.get(k, "")).strip() for k in FIELDS}


def sync(cur, seller_id, sid, client: Sheets | None = None) -> dict:
    client = client or Sheets()
    report = {"products": {}, "orders": {}, "conflicts": []}

    # products: three-way merge against the last snapshot
    sheet_rows = sync_rows.table(client.read(sid, "Products"))
    before = _snapshot(cur, seller_id, "sheet_products")
    app = {r["id"]: r for r in sync_rows.product_rows(cur, seller_id)}
    edits = []
    for row in sheet_rows:
        pid = row.get("id", "")
        if not pid:
            edits.append(row)            # a new product typed into the sheet
            continue
        if pid not in app or pid not in before:
            continue
        sheet, base, mine = _norm(row), _norm(before[pid]), _norm(app[pid])
        merged = dict(mine)
        changed = False
        for field in FIELDS:
            if sheet[field] != base[field]:
                if mine[field] == base[field]:
                    merged[field] = sheet[field]
                    changed = True
                elif mine[field] != sheet[field]:
                    report["conflicts"].append({"id": pid, "field": field, "kept": mine[field]})
        if changed:
            edits.append({"id": pid, **merged})
    plan = sync_rows.plan_products(cur, seller_id, edits)
    report["products"] = {**sync_rows.apply_products(cur, seller_id, plan), "errors": plan["errors"]}
    final = sync_rows.product_rows(cur, seller_id)
    client.write(sid, "Products", [sync_rows.PRODUCT_COLUMNS] + [[r[c] for c in sync_rows.PRODUCT_COLUMNS] for r in final])
    _save_snapshot(cur, seller_id, "sheet_products", final, "id")

    # orders: app is the truth; the sheet may add tracking, outcomes and new orders
    order_sheet = sync_rows.table(client.read(sid, "Orders"))
    previous = {k: v for k, v in _snapshot(cur, seller_id, "sheet_orders").items()}
    oplan = sync_rows.plan_orders(cur, seller_id, order_sheet, previous=previous)
    report["orders"] = sync_rows.apply_orders(cur, seller_id, oplan)
    rows = sync_rows.order_rows(cur, seller_id)
    client.write(sid, "Orders", [sync_rows.ORDER_COLUMNS] + [[r[c] for c in sync_rows.ORDER_COLUMNS] for r in rows])
    _save_snapshot(cur, seller_id, "sheet_orders",
                   [{"ref": r["ref"], "tracking": r["tracking"], "courier": r["courier"], "outcome": r["outcome"]}
                    for r in rows], "ref")
    return report
