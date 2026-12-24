"""An expense typed to the bot as one line (R-031): `350 кафе` → a confirmed manual operation and the usual message."""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from .. import config, i18n, notify, telegram, vault
from ..db import pool
from ..i18n import category_name, pick, t as tr
from ..services import pick_category
from . import manual
from .common import ensure_user, reply_denied, whitelisted


def category_names(c, user_id: int) -> list[tuple[int, list[str]]]:
    """Every category the user can pick, with its names in every UI language. `cash` is left out: a cash purchase
    typed as `500 наличные такси` is not an ATM withdrawal."""
    rows = c.execute("""select id, name, code from categories where (user_id is null or user_id = %s)
                        and code is distinct from 'cash' order by sort, name""", (user_id,)).fetchall()
    return [(r["id"], [r["name"], *(category_name(code, r["code"], r["name"]) for code in i18n.codes())])
            for r in rows]


def handle_entry(msg: dict):
    """`350 кафе` → a confirmed manual operation and a bot message with the usual buttons (R-031).
    The webhook answers Telegram itself, like /start: invariant 7 covers the shortcut ingestion, not the bot."""
    sender, chat_id = msg.get("from") or {}, msg["chat"]["id"]
    if not whitelisted(sender.get("id")):
        reply_denied(msg)
        return
    tz = ZoneInfo(config.settings.server.tz_display)
    now = datetime.now(tz)
    entry = manual.parse_entry(msg["text"], now.date())
    with pool.connection() as c:
        u = ensure_user(c, sender)
        lang = pick(u["lang"], sender.get("language_code"))
        if not entry:
            c.commit()
            telegram.call("sendMessage", chat_id=chat_id, text=tr(lang, "bot.entryHelp"), parse_mode="HTML")
            return
        merchant, category_id, by_word = entry.text or None, None, False
        if entry.direction == "out" and (hit := manual.match_category(entry.text, category_names(c, u["id"]))):
            category_id, by_word = hit[0], True
            merchant = manual.strip_word(entry.text, hit[1]) or None
        kind = "purchase" if entry.direction == "out" else "topup"
        if not by_word:
            category_id = pick_category(c, u["id"], {"kind": kind, "direction": entry.direction, "merchant": merchant})
        when = now if entry.day is None or entry.day == now.date() else datetime.combine(entry.day, now.time(), tz)
        tx_id = c.execute(
            """insert into transactions (user_id, source, occurred_at, direction, kind, currency, category_id,
                                         category_manual, status, edited, confirmed_at, amount, merchant, enc)
               values (%(user)s, 'manual', %(at)s, %(direction)s, %(kind)s, %(currency)s, %(cat)s, %(by_word)s,
                       'parsed', true, now(), %(amount)s, %(merchant)s, %(enc)s) returning id""",
            {"user": u["id"], "at": when, "direction": entry.direction, "kind": kind, "currency": entry.currency,
             "cat": category_id, "by_word": by_word,
             **vault.tx_columns(u["id"], {"amount": entry.amount, "merchant": merchant})},
        ).fetchone()["id"]
        c.commit()
        t = notify.load(c, tx_id)
    sent = telegram.call("sendMessage", chat_id=chat_id, text=notify.render(t), parse_mode="HTML",
                         reply_markup=notify.main_keyboard(t))
    with pool.connection() as c:
        c.execute("update transactions set tg_chat_id = %s, tg_message_id = %s where id = %s",
                  (sent["chat"]["id"], sent["message_id"], tx_id))
        c.commit()
