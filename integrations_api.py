"""Seller API for outside services (/api/seller/...): courier accounts, labels and tracking,
prepaid settings and checks, SMS switch, bills, CSV export/import, Google Sheets sync.
Secrets go in, never come out: the app only ever sees masked values."""
import hashlib
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel, Field

import auth
import billpay
import courier_sync
import couriers
import orders_service as osvc
import prepaid
import secretbox
import sheets
import sms
import sync_rows
from config import public_base_url
from deps import get_db, rate_limit

router = APIRouter(prefix="/api/seller")
MAX_UPLOAD = 3 * 1024 * 1024


def _err(status, code, **detail):
    raise HTTPException(status_code=status, detail={"code": code, **detail})


def _modes(cls):
    out = ["fake"]
    if cls.BASE.get("sandbox") or "base_url" in cls.CONFIG_FIELDS:
        out.append("sandbox")
    out.append("live")
    return out


def _hook_url(code, integration_id):
    return f"{public_base_url()}/api/hooks/courier/{code}/{osvc.hook_token(integration_id)}"


@router.get("/connections")
def connections(seller_id=auth.SellerId, conn=Depends(get_db)):
    cur = conn.cursor()
    try:
        cur.execute("select kind,provider,mode,config,secret_enc,last_ok_at,last_error,id from seller_integrations "
                    "where seller_id=%s", (seller_id,))
        saved = {}
        for kind, provider, mode, config, blob, ok_at, error, iid in cur.fetchall():
            try:
                secrets = secretbox.unseal(blob)
            except secretbox.SecretError:
                secrets = {}
            saved[(kind, provider)] = {
                "mode": mode, "config": config or {}, "secrets": {k: secretbox.mask(v) for k, v in secrets.items()},
                "last_ok_at": ok_at.isoformat() if ok_at else None, "last_error": error,
                "hook_url": _hook_url(provider, iid) if kind == "courier" else None}
        live = couriers.live_enabled()
        courier_list = []
        for code in couriers.API_COURIERS:
            cls = couriers.adapter_class(code)
            courier_list.append({
                "code": code, "name": cls.NAME, "can_book": cls.CAN_BOOK, "can_cancel": cls.CAN_CANCEL,
                "can_label": cls.CAN_LABEL, "secret_fields": list(cls.SECRET_FIELDS),
                "config_fields": list(cls.CONFIG_FIELDS), "required_config": list(cls.REQUIRED_CONFIG),
                "modes": _modes(cls), "live_switched_on": code in live, "source": cls.SPEC.get("source", ""),
                "unverified": cls.SPEC.get("unverified", []), "saved": saved.get(("courier", code))})
        cur.execute("select courier, sms_tracking from sellers where id=%s", (seller_id,))
        courier_setting, sms_on = cur.fetchone()
        pre = next((dict(v, provider=p) for (k, p), v in saved.items() if k == "prepaid"), None)
        sheet = saved.get(("sheets", "google"))
        return {
            "couriers": courier_list, "courier": courier_setting,
            "prepaid": pre, "sms": {"enabled": sms_on, "provider": "sendpk", "mode": sms.mode()},
            "sheets": {"connected": bool(sheet), "spreadsheet_id": (sheet or {}).get("config", {}).get("spreadsheet_id"),
                       "last_sync": (sheet or {}).get("last_ok_at"), "last_error": (sheet or {}).get("last_error"),
                       "service_email": sheets.service_email(), "mode": sheets.mode()},
        }
    finally:
        cur.close()


class CourierAccountIn(BaseModel):
    mode: Literal["fake", "sandbox", "live"] = "fake"
    config: dict[str, str | int | float] = Field(default_factory=dict)
    secrets: dict[str, str] = Field(default_factory=dict)


def _save_integration(cur, seller_id, kind, provider, mode, config, new_secrets, allowed_secrets):
    cur.execute("select id,secret_enc from seller_integrations where seller_id=%s and kind=%s and provider=%s",
                (seller_id, kind, provider))
    row = cur.fetchone()
    secrets = secretbox.unseal(row[1]) if row and row[1] else {}
    for key, value in new_secrets.items():
        if key in allowed_secrets and str(value).strip():   # empty = keep what is saved
            secrets[key] = str(value).strip()[:500]
    import json
    blob = secretbox.seal(secrets) if secrets else None
    if row:
        cur.execute("update seller_integrations set mode=%s, config=%s, secret_enc=%s, last_error=null, "
                    "updated_at=now() where id=%s", (mode, json.dumps(config), blob, row[0]))
        return row[0]
    cur.execute("insert into seller_integrations (seller_id,kind,provider,mode,config,secret_enc) "
                "values (%s,%s,%s,%s,%s,%s) returning id", (seller_id, kind, provider, mode, json.dumps(config), blob))
    return cur.fetchone()[0]


@router.put("/connections/courier/{code}")
def save_courier(code: str, payload: CourierAccountIn, seller_id=auth.SellerId, conn=Depends(get_db)):
    if code not in couriers.API_COURIERS:
        _err(404, "not_found")
    cls = couriers.adapter_class(code)
    if payload.mode not in _modes(cls):
        _err(422, "mode_not_available")
    if payload.mode == "live" and code not in couriers.live_enabled():
        _err(409, "live_not_switched_on")
    config = {k: (str(v).strip()[:300] if isinstance(v, str) else v)
              for k, v in payload.config.items() if k in cls.CONFIG_FIELDS}
    cur = conn.cursor()
    try:
        iid = _save_integration(cur, seller_id, "courier", code, payload.mode, config, payload.secrets,
                                cls.SECRET_FIELDS)
        token = osvc.hook_token(iid)
        cur.execute("update seller_integrations set hook_token_hash=%s where id=%s",
                    (hashlib.sha256(token.encode()).hexdigest(), iid))
        conn.commit()
        return {"ok": True}
    finally:
        cur.close()


@router.post("/connections/courier/{code}/test")
def test_courier(code: str, seller_id=auth.SellerId, conn=Depends(get_db)):
    if code not in couriers.API_COURIERS:
        _err(404, "not_found")
    rate_limit(f"courier-test:{seller_id}", 20, 3600)
    cur = conn.cursor()
    try:
        try:
            couriers.api_adapter(cur, seller_id, code).check()
        except couriers.CourierError as exc:
            cur.execute("update seller_integrations set last_error=%s where seller_id=%s and kind='courier' "
                        "and provider=%s", (str(exc)[:200], seller_id, code))
            conn.commit()
            _err(502, "courier_failed", reason=str(exc)[:200])
        cur.execute("update seller_integrations set last_ok_at=now(), last_error=null where seller_id=%s "
                    "and kind='courier' and provider=%s", (seller_id, code))
        conn.commit()
        return {"ok": True}
    finally:
        cur.close()


@router.delete("/connections/courier/{code}")
def remove_courier(code: str, seller_id=auth.SellerId, conn=Depends(get_db)):
    cur = conn.cursor()
    try:
        cur.execute("delete from seller_integrations where seller_id=%s and kind='courier' and provider=%s",
                    (seller_id, code))
        cur.execute("update sellers set courier='manual' where id=%s and courier=%s", (seller_id, code))
        conn.commit()
        return {"ok": True}
    finally:
        cur.close()


class PrepaidIn(BaseModel):
    provider: Literal["manual", "jazzcash", "safepay"] | None = None
    mode: Literal["fake", "sandbox", "live"] = "fake"
    instructions: str = Field(default="", max_length=400)
    secrets: dict[str, str] = Field(default_factory=dict)


PREPAID_SECRETS = {"jazzcash": ("merchant_id", "password", "integrity_salt"),
                   "safepay": ("api_key", "secret_key", "webhook_secret"), "manual": ()}


@router.put("/connections/prepaid")
def save_prepaid(payload: PrepaidIn, seller_id=auth.SellerId, conn=Depends(get_db)):
    import payments
    cur = conn.cursor()
    try:
        if not payload.provider:
            cur.execute("delete from seller_integrations where seller_id=%s and kind='prepaid'", (seller_id,))
            conn.commit()
            return {"ok": True}
        if payload.provider == "manual":
            if len(payload.instructions.strip()) < 8:
                _err(422, "instructions_required")
            mode = "live"
        else:
            mode = payload.mode
            if mode == "live" and payload.provider not in payments.live_enabled():
                _err(409, "live_not_switched_on")
        cur.execute("delete from seller_integrations where seller_id=%s and kind='prepaid' and provider<>%s",
                    (seller_id, payload.provider))
        _save_integration(cur, seller_id, "prepaid", payload.provider, mode,
                          {"instructions": " ".join(payload.instructions.split())[:400]} if payload.provider == "manual" else {},
                          payload.secrets, PREPAID_SECRETS[payload.provider])
        conn.commit()
        return {"ok": True}
    finally:
        cur.close()


class SmsIn(BaseModel):
    enabled: bool


@router.put("/connections/sms")
def save_sms(payload: SmsIn, seller_id=auth.SellerId, conn=Depends(get_db)):
    cur = conn.cursor()
    try:
        cur.execute("update sellers set sms_tracking=%s where id=%s", (payload.enabled, seller_id))
        conn.commit()
        return {"ok": True}
    finally:
        cur.close()


class SheetIn(BaseModel):
    url: str = Field(min_length=10, max_length=300)


@router.put("/connections/sheets")
def save_sheet(payload: SheetIn, seller_id=auth.SellerId, conn=Depends(get_db)):
    try:
        sid = sheets.spreadsheet_id(payload.url)
    except sheets.SheetsError:
        _err(422, "bad_sheet_link")
    cur = conn.cursor()
    try:
        _save_integration(cur, seller_id, "sheets", "google", "live" if sheets.mode() == "live" else "fake",
                          {"spreadsheet_id": sid}, {}, ())
        cur.execute("delete from sync_snapshots where seller_id=%s", (seller_id,))
        conn.commit()
        return {"ok": True}
    finally:
        cur.close()


@router.post("/sync/sheets")
def sync_sheet(seller_id=auth.SellerId, conn=Depends(get_db)):
    rate_limit(f"sheet-sync:{seller_id}", 30, 3600)
    cur = conn.cursor()
    try:
        cur.execute("select config from seller_integrations where seller_id=%s and kind='sheets' and provider='google'",
                    (seller_id,))
        row = cur.fetchone()
        if not row:
            _err(409, "no_sheet")
        try:
            report = sheets.sync(cur, seller_id, row[0]["spreadsheet_id"])
        except sheets.SheetsError as exc:
            conn.rollback()
            cur.execute("update seller_integrations set last_error=%s where seller_id=%s and kind='sheets'",
                        (str(exc)[:200], seller_id))
            conn.commit()
            _err(502, "sheet_failed", reason=str(exc)[:200])
        cur.execute("update seller_integrations set last_ok_at=now(), last_error=null where seller_id=%s "
                    "and kind='sheets'", (seller_id,))
        conn.commit()
        return report
    finally:
        cur.close()


# ---------- CSV ----------
def _csv(name, text):
    return Response(text, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


@router.get("/export/products.csv")
def export_products(seller_id=auth.SellerId, conn=Depends(get_db)):
    cur = conn.cursor()
    try:
        return _csv("products.csv", sync_rows.to_csv(sync_rows.PRODUCT_COLUMNS, sync_rows.product_rows(cur, seller_id)))
    finally:
        cur.close()


@router.get("/export/orders.csv")
def export_orders(seller_id=auth.SellerId, conn=Depends(get_db)):
    cur = conn.cursor()
    try:
        return _csv("orders.csv", sync_rows.to_csv(sync_rows.ORDER_COLUMNS, sync_rows.order_rows(cur, seller_id)))
    finally:
        cur.close()


async def _body_text(request: Request) -> str:
    raw = await request.body()
    if len(raw) > MAX_UPLOAD:
        _err(413, "too_large")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        _err(415, "not_text")


def _jsonable(plan):
    import json
    return json.loads(json.dumps(plan, default=str))


@router.post("/import/products")
async def import_products(request: Request, apply: bool = Query(default=False), seller_id=auth.SellerId,
                          conn=Depends(get_db)):
    rows = sync_rows.parse_csv(await _body_text(request))
    cur = conn.cursor()
    try:
        plan = sync_rows.plan_products(cur, seller_id, rows)
        result = sync_rows.apply_products(cur, seller_id, plan) if apply else None
        conn.commit()
        return {"plan": _jsonable(plan), "applied": result}
    finally:
        cur.close()


@router.post("/import/orders")
async def import_orders(request: Request, apply: bool = Query(default=False), seller_id=auth.SellerId,
                        conn=Depends(get_db)):
    rows = sync_rows.parse_csv(await _body_text(request))
    cur = conn.cursor()
    try:
        plan = sync_rows.plan_orders(cur, seller_id, rows)
        result = sync_rows.apply_orders(cur, seller_id, plan) if apply else None
        conn.commit()
        return {"plan": _jsonable({k: [{kk: vv for kk, vv in item.items() if kk != "order_id"} for item in v]
                                   for k, v in plan.items()}), "applied": result}
    finally:
        cur.close()


# ---------- labels, tracking, prepaid checks ----------
def _delivery(cur, seller_id, order_id):
    cur.execute("select d.courier_code,d.tracking_no,d.label_url from deliveries d join orders o on o.id=d.order_id "
                "where d.order_id=%s and o.seller_id=%s", (order_id, seller_id))
    row = cur.fetchone()
    if not row:
        _err(404, "not_found")
    return row


@router.get("/orders/{order_id}/label")
def label(order_id: UUID, seller_id=auth.SellerId, conn=Depends(get_db)):
    cur = conn.cursor()
    try:
        code, tracking, label_url = _delivery(cur, seller_id, order_id)
        if not code or not tracking:
            _err(409, "no_label")
        try:
            kind, value = couriers.api_adapter(cur, seller_id, code).label(tracking, label_url)
        except couriers.CourierError as exc:
            _err(502, "courier_failed", reason=str(exc)[:200])
        if kind == "url":
            return RedirectResponse(value, status_code=303)
        return Response(value, media_type="application/pdf",
                        headers={"Content-Disposition": f'inline; filename="label-{tracking}.pdf"',
                                 "Cache-Control": "no-store"})
    finally:
        cur.close()


@router.post("/orders/{order_id}/track")
def refresh_tracking(order_id: UUID, seller_id=auth.SellerId, conn=Depends(get_db)):
    rate_limit(f"track:{seller_id}", 60, 3600)
    cur = conn.cursor()
    try:
        try:
            result = courier_sync.refresh(cur, seller_id, order_id, source="seller")
        except couriers.CourierError as exc:
            conn.commit()
            _err(502, "courier_failed", reason=str(exc)[:200])
        conn.commit()
        return result
    finally:
        cur.close()


class PrepaidDecisionIn(BaseModel):
    decision: Literal["received", "not_received"]


@router.post("/orders/{order_id}/prepaid")
def prepaid_decision(order_id: UUID, payload: PrepaidDecisionIn, seller_id=auth.SellerId, conn=Depends(get_db)):
    cur = conn.cursor()
    try:
        try:
            status = prepaid.seller_decide(cur, seller_id, order_id, payload.decision)
        except prepaid.PrepaidError as exc:
            _err(409, exc.code)
        conn.commit()
        return {"ok": True, "payment": status}
    finally:
        cur.close()


@router.get("/orders/{order_id}/prepaid/proof")
def prepaid_proof(order_id: UUID, seller_id=auth.SellerId, conn=Depends(get_db)):
    cur = conn.cursor()
    try:
        cur.execute("select pr.content_type, pr.data from prepaid_payments pp join payment_proofs pr on pr.id=pp.proof_id "
                    "where pp.order_id=%s and pp.seller_id=%s order by pp.created_at desc limit 1", (order_id, seller_id))
        row = cur.fetchone()
        if not row:
            _err(404, "not_found")
        return Response(bytes(row[1]), media_type=row[0], headers={"Cache-Control": "private, no-store"})
    finally:
        cur.close()


# ---------- bills ----------
@router.get("/bills")
def bills(seller_id=auth.SellerId, conn=Depends(get_db)):
    cur = conn.cursor()
    try:
        import os
        return {"enabled": billpay.enabled(), "methods": billpay.methods(),
                "pay_to": os.getenv("BILL_PAY_TO", "").strip() if billpay.enabled() else "",
                "bills": billpay.bills(cur, seller_id) if billpay.enabled() else []}
    finally:
        cur.close()


def _bill_error(exc):
    _err(409 if exc.code not in ("bad_image", "reference_required") else 422, exc.code, **exc.detail)


@router.post("/bills/{month}/manual")
async def bill_manual(month: str, request: Request, reference: str = Query(default="", max_length=80),
                      seller_id=auth.SellerId, conn=Depends(get_db)):
    data = await request.body()
    cur = conn.cursor()
    try:
        try:
            billpay.submit_manual(cur, seller_id, month, reference, data, request.headers.get("content-type", ""))
        except billpay.BillError as exc:
            conn.rollback()
            _bill_error(exc)
        conn.commit()
        return {"ok": True}
    finally:
        cur.close()


class BillStartIn(BaseModel):
    method: Literal["jazzcash", "safepay"]


@router.post("/bills/{month}/start")
def bill_start(month: str, payload: BillStartIn, seller_id=auth.SellerId, conn=Depends(get_db)):
    cur = conn.cursor()
    try:
        try:
            start = billpay.start_hosted(cur, seller_id, month, payload.method, public_base_url())
        except billpay.BillError as exc:
            conn.commit()      # keep a failed attempt on record
            _bill_error(exc)
        conn.commit()
        return start
    finally:
        cur.close()
