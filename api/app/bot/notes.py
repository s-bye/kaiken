"""A note to an operation from the chat (R-034, D-032).

The 📝 button sends a prompt in reply mode; the user's reply to it becomes the operation's note. A reply straight to the
operation message works the same way. Then the reply and the prompt are deleted, so the chat keeps only the operation
message, redrawn with the note. `-` clears the note. One prompt per chat is open at a time.
"""
from __future__ import annotations

import logging

from psycopg import Connection

from .. import notify, telegram
from ..db import pool
from ..i18n import t as tr
from ..telegram import TelegramError
from .common import whitelisted

log = logging.getLogger("tracker.bot")
MAX_NOTE = 500
CLEAR = {"-", "–", "—"}


def delete_quietly(chat_id: int, message_id: int):
    """Telegram lets a bot delete messages in a private chat for 48 hours; an older one just stays."""
    try:
        telegram.call("deleteMessage", chat_id=chat_id, message_id=message_id)
    except TelegramError as e:
        log.info("deleteMessage failed: %s", e)


def ask_note(c: Connection, chat_id: int, message_id: int, tx_id: int, lang: str):
    """The 📝 button: close an open prompt in this chat, send a new one as a reply to the operation message."""
    old = [r["message_id"] for r in c.execute("delete from note_prompts where chat_id = %s returning message_id",
                                              (chat_id,)).fetchall()]
    c.commit()
    for m in old:
        delete_quietly(chat_id, m)
    sent = telegram.call("sendMessage", chat_id=chat_id, text=tr(lang, "bot.notePrompt"),
                         reply_parameters={"message_id": message_id, "allow_sending_without_reply": True},
                         reply_markup={"force_reply": True, "input_field_placeholder": tr(lang, "bot.notePlaceholder")})
    c.execute("insert into note_prompts (chat_id, message_id, transaction_id) values (%s, %s, %s) "
              "on conflict do nothing", (sent["chat"]["id"], sent["message_id"], tx_id))
    c.commit()


def handle_reply(msg: dict) -> bool:
    """A reply to a note prompt or to an operation message → the note. False: not a note, handle it as usual."""
    sender, chat_id = msg.get("from") or {}, msg["chat"]["id"]
    target = (msg.get("reply_to_message") or {}).get("message_id")
    if not target or not whitelisted(sender.get("id")):
        return False
    with pool.connection() as c:
        user = c.execute("select id from users where telegram_user_id = %s", (sender["id"],)).fetchone()
        prompt = c.execute("delete from note_prompts where chat_id = %s and message_id = %s returning transaction_id",
                           (chat_id, target)).fetchone()
        if prompt:
            t = c.execute("select id from transactions where id = %s and user_id = %s",
                          (prompt["transaction_id"], user and user["id"])).fetchone()
        else:
            t = c.execute("select id from transactions where tg_chat_id = %s and tg_message_id = %s and user_id = %s",
                          (chat_id, target, user and user["id"])).fetchone()
        if not t:
            c.commit()      # a prompt of a row that is gone is closed all the same
            return False
        text = msg["text"].strip()
        note = None if text in CLEAR else text[:MAX_NOTE]
        # a note is not an edit of what the bank sent: `edited` stays, as in the Mini App
        c.execute("update transactions set note = %s, updated_at = now() where id = %s", (note, t["id"]))
        c.commit()
        full = notify.load(c, t["id"])
    delete_quietly(chat_id, msg["message_id"])
    if prompt:
        delete_quietly(chat_id, target)
    if full.get("tg_message_id"):
        try:
            notify.edit(full["tg_chat_id"], full["tg_message_id"], notify.render(full), notify.main_keyboard(full))
        except TelegramError as e:
            log.warning("edit after a note failed: %s", e)
    return True
