"""The month overview: totals per currency, categories, banks, days, top merchants."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends

from .. import config, vault
from ..db import pool
from .auth import current_user

router = APIRouter()


def month_range(month: str | None) -> tuple[date, date]:
    try:
        y, m = map(int, (month or "").split("-"))
        start = date(y, m, 1)
    except ValueError:
        t = datetime.now().date()
        start = date(t.year, t.month, 1)
    end = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    return start, end


def group(rows: list[dict], key, keep=()) -> list[dict]:
    """Sum of amounts and count per `key`, largest first; `keep` copies columns that are the same in the group."""
    out: dict = {}
    for t in rows:
        g = out.setdefault(key(t), {**{k: t[k] for k in keep}, "total": Decimal(0), "n": 0})
        g["total"] += t["amount"] or 0
        g["n"] += 1
    return sorted(out.values(), key=lambda g: -g["total"])


@router.get("/summary")
def summary(month: str | None = None, currency: str = "KGS", u=Depends(current_user)):
    start, end = month_range(month)
    tz = config.settings.server.tz_display
    with pool.connection() as c:
        # summed in Python: amounts and merchants may be sealed (D-034)
        rows = vault.open_all(c.execute(
            f"""select t.currency, t.direction, t.kind, coalesce(t.bank, '?') as bank,
                       (t.occurred_at at time zone %(tz)s)::date as day,
                       c.id, c.name, c.code, c.emoji, c.color, {vault.TX_COLUMNS}
                from transactions t left join categories c on c.id = t.category_id
                where t.user_id = %(u)s and t.status = 'parsed'
                  and t.pair_id is null                 -- own accounts: neither spending nor income (D-028)
                  and t.occurred_at >= (%(start)s::timestamp at time zone %(tz)s)
                  and t.occurred_at <  (%(end)s::timestamp at time zone %(tz)s)
                order by t.occurred_at, t.id""", {"u": u["id"], "start": start, "end": end, "tz": tz}).fetchall())
        pending = c.execute("select count(*) as n from transactions where user_id = %s and status = 'unparsed'",
                            (u["id"],)).fetchone()["n"]

    totals: dict[str, dict] = {}
    for t in rows:
        s = totals.setdefault(t["currency"], {"currency": t["currency"], "spent": Decimal(0), "transfers_out": Decimal(0),
                                              "income": Decimal(0), "n_out": 0})
        if t["direction"] == "out":
            s["transfers_out" if t["kind"] == "transfer" else "spent"] += t["amount"] or 0
            s["n_out"] += 1
        elif t["direction"] == "in":
            s["income"] += t["amount"] or 0

    out = [t for t in rows if t["direction"] == "out" and t["currency"] == currency]
    spent = [t for t in out if t["kind"] != "transfer"]
    daily = sorted(group(spent, lambda t: t["day"], ("day",)), key=lambda g: g["day"])
    return {"month": start.strftime("%Y-%m"),
            "totals": sorted(totals.values(), key=lambda s: (s["currency"] != "KGS", s["currency"] or "")),
            "by_category": group(out, lambda t: t["id"], ("id", "name", "code", "emoji", "color")),
            "by_bank": group(spent, lambda t: t["bank"], ("bank",)),
            "daily": [{"day": g["day"], "total": g["total"]} for g in daily],
            "top_merchants": group([t for t in out if t["merchant"] is not None], lambda t: t["merchant"],
                                   ("merchant",))[:10],
            "unparsed": pending}
