"""Fake mode: answer outbound HTTP from recorded responses instead of the network.

Fixtures live in fixtures/<provider>/*.json. Each one says where its shape comes
from ("source"), which request it answers ("match": method + path ending) and what
to send back ("status" plus "json", "text" or "pdf"). They are written from the
provider's documentation or from community client code (see each file's source) —
never captured from a live account, because no live account has been used yet.

Placeholders in recorded bodies: {{tracking}} becomes a tracking number derived
from the request (stable per order), {{ref}} the merchant reference if one was sent.
A fixture may list "sequence": several bodies served in turn for the same tracking
number (for example in transit, then delivered), so a demo moves forward.
"""
import hashlib
import json
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent / "fixtures"
_seen: dict[str, int] = {}   # how many times a sequence was asked for, per key


def load(provider):
    folder = ROOT / provider
    fixtures = []
    for path in sorted(folder.glob("*.json")):
        item = json.loads(path.read_text(encoding="utf-8"))
        item["_name"] = path.stem
        fixtures.append(item)
    return fixtures


def _body_text(request):
    try:
        return request.content.decode("utf-8", "replace")
    except Exception:
        return ""


def _tracking_for(request, digits=11):
    seed = _body_text(request) + str(request.url.params)
    number = int(hashlib.sha256(seed.encode()).hexdigest(), 16)
    return str(number)[:digits]


def _ref_from(request):
    text = _body_text(request)
    for key in ("orderRefNumber", "referenceno", "booked_packet_order_id", "order_id", "custRefNo"):
        marker = f'"{key}":"'
        if marker in text.replace('": "', '":"'):
            compact = text.replace('": "', '":"')
            return compact.split(marker, 1)[1].split('"', 1)[0]
    return ""


def _fill(value, tracking, ref):
    if isinstance(value, str):
        return value.replace("{{tracking}}", tracking).replace("{{ref}}", ref)
    if isinstance(value, list):
        return [_fill(v, tracking, ref) for v in value]
    if isinstance(value, dict):
        return {k: _fill(v, tracking, ref) for k, v in value.items()}
    return value


def _sequence_key(request, fixture):
    for part in (str(request.url.params), _body_text(request), request.url.path):
        if part:
            return f"{fixture['_name']}:{hashlib.sha256(part.encode()).hexdigest()[:16]}"
    return fixture["_name"]


def transport(provider, *, digits=11, overrides=None, record=None):
    """An httpx transport that serves provider fixtures. `overrides` maps fixture
    names to replacement dicts (tests use it to replay error replies). `record`, if
    given, is a list that receives every request (tests inspect what was sent)."""
    fixtures = load(provider)
    overrides = overrides or {}

    def handler(request: httpx.Request):
        if record is not None:
            record.append(request)
        for fixture in fixtures:
            match = fixture.get("match", {})
            if match.get("method", "GET").upper() != request.method:
                continue
            path = request.url.path.rstrip("/")
            if "contains" in match:
                if match["contains"] not in path:
                    continue
            elif not path.endswith(match.get("path", "").rstrip("/")):
                continue
            if match.get("param") and match["param"] not in str(request.url.params) + _body_text(request):
                continue
            chosen = overrides.get(fixture["_name"], fixture)
            if "sequence" in chosen:
                key = _sequence_key(request, fixture)
                step = _seen.get(key, 0)
                _seen[key] = step + 1
                chosen = {**chosen, **chosen["sequence"][min(step, len(chosen["sequence"]) - 1)]}
            tracking = _tracking_for(request, digits)
            ref = _ref_from(request)
            status = chosen.get("status", 200)
            if "pdf" in chosen:
                return httpx.Response(status, content=fake_pdf(chosen["pdf"]),
                                      headers={"content-type": "application/pdf"})
            if "text" in chosen:
                return httpx.Response(status, text=_fill(chosen["text"], tracking, ref))
            return httpx.Response(status, json=_fill(chosen.get("json"), tracking, ref))
        return httpx.Response(404, json={"error": f"no recorded response for {request.method} {request.url.path}"})

    return httpx.MockTransport(handler)


def reset():
    _seen.clear()


def fake_pdf(text):
    """A tiny valid one-page PDF with a line of text (fake labels)."""
    safe = "".join(c for c in str(text) if c.isascii() and c not in "()\\")[:80]
    stream = f"BT /F1 18 Tf 40 760 Td ({safe}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)
