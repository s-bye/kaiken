"""Mini App auth (D-013): `Authorization: tma <initData>` → the user row, created on the first request."""
from __future__ import annotations

from fastapi import HTTPException, Request

from .. import config, i18n
from ..db import pool
from ..security import check_init_data


def user_from_init_data(init_data: str) -> dict:
    token = config.bot_token()
    if not token:
        raise HTTPException(503, "Telegram is not configured")
    tg = check_init_data(init_data, token, config.settings.telegram.init_data_max_age_sec)
    if not tg:
        raise HTTPException(401, "invalid or expired initData")
    if tg["id"] not in config.settings.telegram.allowed_user_ids:
        raise HTTPException(403, "this Telegram account is not allowed")
    with pool.connection() as c:
        u = c.execute("select id, notify, lang from users where telegram_user_id = %s", (tg["id"],)).fetchone()
        if not u:
            u = c.execute("""insert into users (telegram_user_id) values (%s)
                             on conflict (telegram_user_id) do update set telegram_user_id = excluded.telegram_user_id
                             returning id, notify, lang""", (tg["id"],)).fetchone()
        if u["lang"] is None:
            # first visit (or a user from before D-025): start from Telegram's language (D-025)
            u = {**u, "lang": i18n.pick(tg.get("language_code"))}
            c.execute("update users set lang = %s where id = %s", (u["lang"], u["id"]))
        c.commit()
    return {**u, "telegram_user_id": tg["id"], "name": tg.get("first_name") or tg.get("username") or ""}


def current_user(request: Request) -> dict:
    h = request.headers.get("authorization", "")
    if h[:4].lower() != "tma ":
        raise HTTPException(401, "open the app from Telegram")
    return user_from_init_data(h[4:].strip())
