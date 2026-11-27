"""What every bot handler needs: the whitelist, the user's language and row, the refusal, the Mini App button."""
from __future__ import annotations

from .. import config, telegram
from ..db import pool
from ..i18n import pick, t as tr


def whitelisted(tg_id) -> bool:
    return tg_id in config.settings.telegram.allowed_user_ids


def user_lang(tg_user: dict) -> str:
    """The language the user chose in the Mini App (D-025), else Telegram's, else the default."""
    with pool.connection() as c:
        row = c.execute("select lang from users where telegram_user_id = %s", (tg_user.get("id"),)).fetchone()
    return pick(row and row["lang"], tg_user.get("language_code"))



def reply_denied(msg: dict):
    sender = msg.get("from") or {}
    telegram.call("sendMessage", chat_id=msg["chat"]["id"],
                  text=tr(pick(sender.get("language_code")), "bot.startDenied", id=sender.get("id")))



def ensure_user(c, sender: dict) -> dict:
    """The sender's row; a whitelisted user who never opened the Mini App gets one, as on the first Mini App visit."""
    u = c.execute("select id, lang from users where telegram_user_id = %s", (sender["id"],)).fetchone()
    if not u:
        u = c.execute("""insert into users (telegram_user_id, lang) values (%s, %s)
                         on conflict (telegram_user_id) do update set telegram_user_id = excluded.telegram_user_id
                         returning id, lang""", (sender["id"], pick(sender.get("language_code")))).fetchone()
    return u


def open_button(lang: str) -> dict:
    """Opens the Mini App; web_app buttons need HTTPS, a plain link keeps local development usable."""
    url = config.settings.server.public_url + "/"
    label = tr(lang, "bot.openTracker")
    return {"text": label, "web_app": {"url": url}} if url.startswith("https://") else {"text": label, "url": url}
