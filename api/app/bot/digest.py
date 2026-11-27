"""Quick summaries in the bot (R-032): /today, /week, /month and the period buttons under them.

A period runs from its start (local midnight, Monday, the 1st, in `server.tz_display`, invariant 6) to now and is
compared with the same stretch of the previous period ("yesterday by this time"). Spent = parsed outgoing operations
that are not transfers, in KGS, as in the Mini App overview; other currencies are listed apart (R-010).
"""
from __future__ import annotations

import html
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from psycopg import Connection

from .. import config
from ..i18n import category_name, t as tr
from ..notify import fmt_amount
from .common import open_button

PERIODS = ("today", "week", "month")
BASE_CURRENCY = "KGS"
TOP = 5


@dataclass
class Window:
    start: datetime
    end: datetime
    prev_start: datetime
    prev_end: datetime


def prev_month_start(d: date) -> date:
    return date(d.year - (d.month == 1), (d.month - 2) % 12 + 1, 1)


def window(period: str, now: datetime) -> Window:
    """`now` is aware, in the display time zone. The previous stretch is as long as the current one, cut at the
    previous period's end (March 31 → February has no 31st)."""
    tz, today = now.tzinfo, now.date()
    if period == "today":
        start_d, prev_d, next_prev = today, today - timedelta(days=1), today
    elif period == "week":
        start_d = today - timedelta(days=today.weekday())
        prev_d, next_prev = start_d - timedelta(days=7), start_d
    else:
        start_d = today.replace(day=1)
        prev_d, next_prev = prev_month_start(start_d), start_d
    start = datetime.combine(start_d, datetime.min.time(), tz)
    prev_start = datetime.combine(prev_d, datetime.min.time(), tz)
    prev_end = min(prev_start + (now - start), datetime.combine(next_prev, datetime.min.time(), tz))
    return Window(start, now, prev_start, prev_end)


def totals(c: Connection, user_id: int, start: datetime, end: datetime) -> list[dict]:
    return c.execute(
        """select currency,
                  coalesce(sum(amount) filter (where direction = 'out' and kind <> 'transfer'), 0) as spent,
                  coalesce(sum(amount) filter (where direction = 'in'), 0) as income,
                  count(*) filter (where direction = 'out' and kind <> 'transfer') as n
           from transactions
           where user_id = %s and status = 'parsed' and pair_id is null      -- own accounts don't count (D-028)
             and occurred_at >= %s and occurred_at < %s
           group by currency""", (user_id, start, end)).fetchall()


def by_category(c: Connection, user_id: int, start: datetime, end: datetime) -> list[dict]:
    return c.execute(
        """select c.name, c.code, c.emoji, sum(t.amount) as total
           from transactions t left join categories c on c.id = t.category_id
           where t.user_id = %s and t.status = 'parsed' and t.direction = 'out' and t.kind <> 'transfer'
             and t.currency = %s and t.occurred_at >= %s and t.occurred_at < %s
           group by 1, 2, 3 order by total desc, 1""", (user_id, BASE_CURRENCY, start, end)).fetchall()


def render(c: Connection, user_id: int, lang: str, period: str, now: datetime | None = None) -> str:
    """The summary text (HTML). Category names come from the DB and are escaped."""
    e = html.escape
    now = now or datetime.now(ZoneInfo(config.settings.server.tz_display))
    w = window(period, now)
    cur = {r["currency"]: r for r in totals(c, user_id, w.start, w.end)}
    prev = {r["currency"]: r for r in totals(c, user_id, w.prev_start, w.prev_end)}
    base = cur.get(BASE_CURRENCY) or {"spent": Decimal(0), "income": Decimal(0), "n": 0}
    money = lambda a: fmt_amount(a, BASE_CURRENCY, lang=lang)

    span = w.start.strftime("%d.%m") if period == "today" else f"{w.start:%d.%m}–{now:%d.%m}"
    lines = [f"📊 <b>{e(tr(lang, f'digest.{period}'))}</b> · {span}"]
    if not base["n"]:
        lines.append(e(tr(lang, "digest.empty")))
    else:
        lines.append(f"{e(tr(lang, 'digest.spent'))}: <b>{e(money(base['spent']))}</b>"
                     f" · {e(tr(lang, 'digest.count', n=base['n']))}")
    before = (prev.get(BASE_CURRENCY) or {}).get("spent") or Decimal(0)
    if before or base["n"]:
        delta = ""
        if before:
            pct = round((base["spent"] - before) * 100 / before)
            delta = f" ({'▲' if pct > 0 else '▼'} {abs(pct)}%)" if pct else " (=)"
        lines.append(e(tr(lang, f"digest.prev.{period}", amount=money(before))) + delta)

    cats = by_category(c, user_id, w.start, w.end)
    if cats:
        lines.append("")
        for r in cats[:TOP]:
            name = category_name(lang, r["code"], r["name"]) or tr(lang, "category.none")
            lines.append(f"{r['emoji'] or '🏷'} {e(name)} — {e(fmt_amount(r['total'], None, lang=lang))}")
        if rest := sum((r["total"] for r in cats[TOP:]), Decimal(0)):
            lines.append(e(tr(lang, "digest.rest", amount=fmt_amount(rest, None, lang=lang))))

    extra = []
    if base["income"]:
        extra.append(e(tr(lang, "digest.income", amount=fmt_amount(base["income"], BASE_CURRENCY, "in", lang))))
    others = [fmt_amount(r["spent"], k, lang=lang) for k, r in sorted(cur.items()) if k != BASE_CURRENCY and r["spent"]]
    if others:
        extra.append(e(tr(lang, "digest.other", list=" · ".join(others))))
    pending = c.execute("select count(*) as n from transactions where user_id = %s and status = 'unparsed'",
                        (user_id,)).fetchone()["n"]
    if pending:
        extra.append("❓ " + e(tr(lang, "digest.unparsed", n=pending)))
    if extra:
        lines += ["", *extra]
    return "\n".join(lines)


def keyboard(lang: str, period: str) -> dict:
    """The period switch; the open period is marked."""
    row = [{"text": ("• " if p == period else "") + tr(lang, f"digest.{p}"), "callback_data": f"p:{p}"}
           for p in PERIODS]
    return {"inline_keyboard": [row, [open_button(lang)]]}
