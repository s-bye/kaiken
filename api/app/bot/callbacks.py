"""The buttons under bot messages: n: note (D-032), r: reject (deletes the row), c: category list, s: set category,
b: back (D-022); u: not my own transfer, splits the pair (D-028); p: a summary's period (R-032); a: accept, only under
messages sent before D-032. Only a whitelisted owner of the operation can change it.
"""
from __future__ import annotations

import logging

from .. import notify, telegram
from ..db import pool
from ..i18n import category_name, pick, t as tr
from ..telegram import TelegramError
from .commands import press_period
from .common import whitelisted
from .notes import ask_note

log = logging.getLogger("tracker.bot")


def parse_data(data: str) -> tuple[str, int, int | None] | None:
    parts = (data or "").split(":")
    try:
        if len(parts) == 2 and parts[0] in ("n", "a", "r", "c", "b", "u"):
            return parts[0], int(parts[1]), None
        if len(parts) == 3 and parts[0] == "s":
            return "s", int(parts[1]), int(parts[2])
    except ValueError:
        pass
    return None


def handle_callback(cq: dict):
    sender = cq.get("from") or {}
    tg_id = sender.get("id")
    msg = cq.get("message") or {}
    chat_id, message_id = (msg.get("chat") or {}).get("id"), msg.get("message_id")
    data = cq.get("data", "")
    parsed = parse_data(data)
    answer, text, keyboard = "", None, None
    if data.startswith("p:"):
        answer, text, keyboard = press_period(cq, data[2:])
    elif not whitelisted(tg_id) or not parsed:
        answer = tr(pick(sender.get("language_code")), "bot.noAccess" if parsed else "bot.unknown")
    else:
        answer, text, keyboard = apply_action(tg_id, chat_id, message_id, *parsed, sender.get("language_code"))
    # answer first: the button's spinner stops as soon as the change is saved, before the message is redrawn
    try:
        telegram.call("answerCallbackQuery", callback_query_id=cq["id"], text=answer)
    except TelegramError as e:
        log.warning("answerCallbackQuery failed: %s", e)
    if text is not None or keyboard is not None:
        try:
            if text is not None:
                notify.edit(chat_id, message_id, text, keyboard)
            else:
                telegram.call("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id, reply_markup=keyboard)
        except TelegramError as e:
            if not e.not_modified:
                log.warning("edit after callback failed: %s", e)


def apply_action(tg_id: int, chat_id, message_id, action: str, tx_id: int, arg: int | None, tg_lang: str | None = None):
    """DB part of a button press. Returns (answer, new text or None, new keyboard or None), in the user's language."""
    with pool.connection() as c:
        user = c.execute("select id, lang from users where telegram_user_id = %s", (tg_id,)).fetchone()
        lang = pick(user and user["lang"], tg_lang)
        t = c.execute("select id, status, duplicate_of from transactions where id = %s and user_id = %s",
                      (tx_id, user["id"] if user else None)).fetchone()
        if t and t["status"] == "duplicate" and t["duplicate_of"]:
            t = c.execute("select id from transactions where id = %s and user_id = %s",
                          (t["duplicate_of"], user["id"])).fetchone()
        if not t:
            c.rollback()
            return tr(lang, "bot.notFound"), None, {"inline_keyboard": []}
        tx_id = t["id"]
        # the message the button is under now belongs to this row (e.g. a merged push's message)
        c.execute("update transactions set tg_chat_id = %s, tg_message_id = %s where id = %s",
                  (chat_id, message_id, tx_id))

        if action == "n":
            c.commit()
            ask_note(c, chat_id, message_id, tx_id, lang)
            return "", None, None
        if action == "r":
            full = notify.load(c, tx_id)
            # raw_events stays (D-002, D-022); a transfer between own accounts goes with both halves (D-028)
            c.execute("delete from transactions where id = %s or (id = %s and pair_id = %s)",
                      (tx_id, full["pair_id"], tx_id))
            c.commit()
            return tr(lang, "bot.rejected"), notify.render_deleted(full), None
        if action == "u":
            pair = c.execute("select pair_id from transactions where id = %s", (tx_id,)).fetchone()["pair_id"]
            if pair:
                # marked as edited by hand: a reparse must not link them again
                c.execute("update transactions set pair_id = null, edited = true, updated_at = now() "
                          "where id in (%s, %s)", (tx_id, pair))
                notify.enqueue(c, "tx_new", pair)   # the other half gets its own message, if the user wants it
            answer = tr(lang, "bot.unpaired")
        elif action == "a":
            c.execute("update transactions set confirmed_at = coalesce(confirmed_at, now()), updated_at = now() "
                      "where id = %s", (tx_id,))
            answer = tr(lang, "bot.accepted")
        elif action == "s":
            cat = c.execute("select name, code from categories where id = %s and (user_id is null or user_id = %s)",
                            (arg, user["id"])).fetchone()
            if not cat:
                c.rollback()
                return tr(lang, "bot.categoryNotFound"), None, None
            c.execute("update transactions set category_id = %s, category_manual = true, updated_at = now() "
                      "where id = %s", (arg, tx_id))
            answer = tr(lang, "bot.categorySet", name=category_name(lang, cat["code"], cat["name"]))
        elif action == "c":
            full = notify.load(c, tx_id)
            kb = notify.category_keyboard(c, full)
            c.commit()
            return "", None, kb
        else:  # "b": back to the main buttons
            answer = ""
        full = notify.load(c, tx_id)
        c.commit()
    return answer, notify.render(full), notify.main_keyboard(full)
