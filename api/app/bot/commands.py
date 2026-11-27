"""/start, /help and the quick summaries /today /week /month with their period buttons (R-032)."""
from __future__ import annotations

from .. import telegram
from ..db import pool
from ..i18n import pick, t as tr
from . import digest
from .common import ensure_user, open_button, reply_denied, user_lang, whitelisted


def handle_start(msg: dict):
    sender = msg.get("from") or {}
    if not whitelisted(sender.get("id")):
        reply_denied(msg)
        return
    lang = user_lang(sender)
    telegram.call("sendMessage", chat_id=msg["chat"]["id"], text=tr(lang, "bot.startText"),
                  reply_markup={"inline_keyboard": [[open_button(lang)]]})


def handle_help(msg: dict):
    sender = msg.get("from") or {}
    if not whitelisted(sender.get("id")):
        reply_denied(msg)
        return
    telegram.call("sendMessage", chat_id=msg["chat"]["id"], text=tr(user_lang(sender), "bot.entryHelp"),
                  parse_mode="HTML")



def handle_digest(msg: dict, period: str):
    sender = msg.get("from") or {}
    if not whitelisted(sender.get("id")):
        reply_denied(msg)
        return
    with pool.connection() as c:
        u = ensure_user(c, sender)
        lang = pick(u["lang"], sender.get("language_code"))
        text = digest.render(c, u["id"], lang, period)
        c.commit()
    telegram.call("sendMessage", chat_id=msg["chat"]["id"], text=text, parse_mode="HTML",
                  reply_markup=digest.keyboard(lang, period))


def press_period(cq: dict, period: str) -> tuple[str, str | None, dict | None]:
    """A period button under a summary: the same message, another period."""
    sender = cq.get("from") or {}
    if not whitelisted(sender.get("id")) or period not in digest.PERIODS:
        return tr(pick(sender.get("language_code")), "bot.noAccess" if period in digest.PERIODS else "bot.unknown"), None, None
    with pool.connection() as c:
        u = ensure_user(c, sender)
        lang = pick(u["lang"], sender.get("language_code"))
        text = digest.render(c, u["id"], lang, period)
        c.commit()
    return "", text, digest.keyboard(lang, period)
