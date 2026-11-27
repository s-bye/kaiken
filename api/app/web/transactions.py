"""Operations: list, one, raw event, edit, manual add, delete, reparse. Bot messages follow through the outbox (D-022)."""
from __future__ import annotations

from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import config, notify
from ..db import pool
from ..services import apply_merchant_rule, parse_ts, pick_category, reparse
from .auth import current_user
from .summary import month_range

router = APIRouter()


TX_SELECT = """select t.id, t.source, t.occurred_at, t.bank, t.card, t.direction, t.kind, t.amount,
                 t.currency, t.merchant, t.balance, t.category_id, t.status, t.note, t.duplicate_of, t.edited,
                 t.confirmed_at, t.pair_id, pb.bank as pair_bank, c.name as category, c.code as category_code, c.emoji, c.color,
                 case when t.status in ('unparsed','ignored') then
                      coalesce(e.payload->'push'->>'body', e.payload->'push'->>'text', e.payload->'wallet'->>'text') end as raw_text,
                 e.payload->'push'->>'title' as raw_title
               from transactions t left join categories c on c.id = t.category_id
               left join raw_events e on e.id = t.raw_event_id
               left join transactions pb on pb.id = t.pair_id"""


@router.get("/transactions")
def transactions(month: str | None = None, status: str = "parsed", category_id: int | None = None,
                 bank: str | None = None, q: str | None = None, unconfirmed: bool = False, limit: int = 300,
                 u=Depends(current_user)):
    start, end = month_range(month)
    where = ["t.user_id = %(u)s"]
    p = {"u": u["id"], "start": start, "end": end, "tz": config.settings.server.tz_display, "limit": min(limit, 1000)}
    if status != "unparsed":  # the unparsed queue is shown in full, without a month filter
        where.append("t.occurred_at >= (%(start)s::timestamp at time zone %(tz)s) "
                     "and t.occurred_at < (%(end)s::timestamp at time zone %(tz)s)")
    if status != "all":
        where.append("t.status = %(status)s"); p["status"] = status
    if category_id is not None:
        where.append("t.category_id = %(cat)s" if category_id else "t.category_id is null"); p["cat"] = category_id
    if bank:
        where.append("t.bank = %(bank)s"); p["bank"] = bank
    if q:
        where.append("(t.merchant ilike %(q)s or t.note ilike %(q)s)"); p["q"] = f"%{q}%"
    if unconfirmed:
        where.append("t.confirmed_at is null")
    with pool.connection() as c:
        return c.execute(f"{TX_SELECT} where {' and '.join(where)} order by t.occurred_at desc limit %(limit)s",
                         p).fetchall()


@router.get("/transactions/{tx_id}")
def transaction(tx_id: int, u=Depends(current_user)):
    """One operation — the Mini App opens it from the bot's "Edit" button (`/?tx=<id>`)."""
    with pool.connection() as c:
        row = c.execute(f"{TX_SELECT} where t.id = %(id)s and t.user_id = %(u)s", {"id": tx_id, "u": u["id"]}).fetchone()
    if not row:
        raise HTTPException(404, "операция не найдена")
    return row


@router.get("/transactions/{tx_id}/raw")
def raw(tx_id: int, u=Depends(current_user)):
    with pool.connection() as c:
        row = c.execute("""select e.* from transactions t join raw_events e on e.id = t.raw_event_id
                           where t.id = %s and t.user_id = %s""", (tx_id, u["id"])).fetchone()
    if not row:
        raise HTTPException(404)
    return row


class TxPatch(BaseModel):
    category_id: int | None = None
    apply_rule: bool = False          # remember "this merchant -> this category"
    merchant: str | None = None
    amount: Decimal | None = None
    currency: str | None = None
    direction: Literal["out", "in"] | None = None
    kind: Literal["purchase", "payment", "transfer", "withdrawal", "topup", "refund", "fee", "other"] | None = None
    status: Literal["parsed", "ignored"] | None = None
    note: str | None = None
    occurred_at: str | None = None
    confirmed: bool | None = None     # "Accept" from the Mini App (D-022)


@router.patch("/transactions/{tx_id}")
def patch_tx(tx_id: int, body: TxPatch, u=Depends(current_user)):
    data = body.model_dump(exclude_unset=True)
    apply_rule = data.pop("apply_rule", False)
    confirmed = data.pop("confirmed", None)
    with pool.connection() as c:
        t = c.execute("select * from transactions where id = %s and user_id = %s for update", (tx_id, u["id"])).fetchone()
        if not t:
            raise HTTPException(404)
        sets, p = [], {"id": tx_id}
        for k in ("merchant", "amount", "currency", "direction", "kind", "status", "note"):
            if k in data:
                sets.append(f"{k} = %({k})s"); p[k] = data[k]
        if "occurred_at" in data:
            sets.append("occurred_at = %(occurred_at)s"); p["occurred_at"] = parse_ts(data["occurred_at"])
        if set(data) - {"category_id", "note", "status"}:
            sets.append("edited = true")
        if "category_id" in data:
            sets += ["category_id = %(category_id)s", "category_manual = true"]; p["category_id"] = data["category_id"]
        if data.get("status") == "parsed" and (data.get("amount") or t["amount"]) is None:
            raise HTTPException(400, "для статуса parsed нужна сумма")
        if confirmed is not None:
            sets.append("confirmed_at = now()" if confirmed else "confirmed_at = null")
        if sets:
            c.execute(f"update transactions set {', '.join(sets)}, updated_at = now() where id = %(id)s", p)
        n = 0
        merchant = data.get("merchant") or t["merchant"]
        if apply_rule and data.get("category_id") and merchant:
            n = apply_merchant_rule(c, u["id"], merchant, data["category_id"])
        if sets:
            notify.enqueue(c, "tx_sync", tx_id)   # keep the bot message in step (D-022)
        c.commit()
    return {"ok": True, "rule_applied_to": n}


class TxIn(BaseModel):
    amount: Decimal
    currency: str = "KGS"
    direction: Literal["out", "in"] = "out"
    kind: Literal["purchase", "payment", "transfer", "withdrawal", "topup", "refund", "fee", "other"] = "purchase"
    merchant: str | None = None
    category_id: int | None = None
    note: str | None = None
    occurred_at: str | None = None
    bank: str | None = "Наличные"


@router.post("/transactions")
def add_tx(body: TxIn, u=Depends(current_user)):
    with pool.connection() as c:
        cat = body.category_id or pick_category(c, u["id"], body.model_dump())
        row = c.execute(
            """insert into transactions (user_id, source, occurred_at, bank, direction, kind, amount, currency, merchant,
                                         category_id, category_manual, note, status, edited)
               values (%s,'manual',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'parsed',true) returning id""",
            (u["id"], parse_ts(body.occurred_at), body.bank, body.direction, body.kind, body.amount,
             body.currency.upper()[:3], body.merchant, cat, body.category_id is not None, body.note)).fetchone()
        c.commit()
    return row


@router.delete("/transactions/{tx_id}")
def delete_tx(tx_id: int, u=Depends(current_user)):
    """Delete the operation (D-022). Its raw event stays in raw_events (D-002); reparse doesn't bring it back."""
    with pool.connection() as c:
        t = c.execute("select id, pair_id from transactions where id = %s and user_id = %s", (tx_id, u["id"])).fetchone()
        if not t:
            raise HTTPException(404, "операция не найдена")
        # a transfer between own accounts goes with both halves; the message is on one of them (D-028)
        ids = [tx_id] + ([t["pair_id"]] if t["pair_id"] else [])
        for i in ids:
            notify.enqueue_deleted(c, {"id": i})
        c.execute("delete from transactions where id = any(%s) and user_id = %s", (ids, u["id"]))
        c.commit()
    return {"ok": True}


@router.post("/reparse")
def do_reparse(u=Depends(current_user)):
    with pool.connection() as c:
        res = reparse(c, u["id"])
        c.commit()
    return res
