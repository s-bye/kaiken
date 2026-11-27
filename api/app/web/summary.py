"""The month overview: totals per currency, categories, banks, days, top merchants."""
from __future__ import annotations

from datetime import date, datetime

from fastapi import APIRouter, Depends

from .. import config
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


BASE = """from transactions t left join categories c on c.id = t.category_id
          where t.user_id = %(u)s and t.status = 'parsed'
            and t.pair_id is null                 -- own accounts: neither spending nor income (D-028)
            and t.occurred_at >=(%(start)s::timestamp at time zone %(tz)s)
            and t.occurred_at <  (%(end)s::timestamp at time zone %(tz)s)"""


@router.get("/summary")
def summary(month: str | None = None, currency: str = "KGS", u=Depends(current_user)):
    start, end = month_range(month)
    p = {"u": u["id"], "start": start, "end": end, "tz": config.settings.server.tz_display, "cur": currency}
    with pool.connection() as c:
        totals = c.execute(f"""select t.currency,
                 coalesce(sum(t.amount) filter (where direction='out' and kind <> 'transfer'), 0) as spent,
                 coalesce(sum(t.amount) filter (where direction='out' and kind = 'transfer'), 0) as transfers_out,
                 coalesce(sum(t.amount) filter (where direction='in'), 0) as income,
                 count(*) filter (where direction='out') as n_out
               {BASE} group by t.currency order by t.currency <> 'KGS', t.currency""", p).fetchall()
        by_cat = c.execute(f"""select c.id, c.name, c.code, c.emoji, c.color,
                 sum(t.amount) as total, count(*) as n
               {BASE} and t.direction = 'out' and t.currency = %(cur)s group by 1,2,3,4,5 order by total desc""", p).fetchall()
        by_bank = c.execute(f"""select coalesce(t.bank, '?') as bank, sum(t.amount) as total, count(*) as n
               {BASE} and t.direction = 'out' and t.kind <> 'transfer' and t.currency = %(cur)s
               group by 1 order by total desc""", p).fetchall()
        daily = c.execute(f"""select (t.occurred_at at time zone %(tz)s)::date as day, sum(t.amount) as total
               {BASE} and t.direction = 'out' and t.kind <> 'transfer' and t.currency = %(cur)s
               group by 1 order by 1""", p).fetchall()
        top = c.execute(f"""select t.merchant, sum(t.amount) as total, count(*) as n
               {BASE} and t.direction = 'out' and t.merchant is not null and t.currency = %(cur)s
               group by 1 order by total desc limit 10""", p).fetchall()
        pending = c.execute("select count(*) as n from transactions where user_id = %s and status = 'unparsed'",
                            (u["id"],)).fetchone()["n"]
    return {"month": start.strftime("%Y-%m"), "totals": totals, "by_category": by_cat, "by_bank": by_bank,
            "daily": daily, "top_merchants": top, "unparsed": pending}
