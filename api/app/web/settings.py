"""The user, their language (D-025) and bot notification kinds (D-022)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import config, i18n, notify
from ..config import NotifyKind
from ..db import pool
from .auth import current_user

router = APIRouter()


@router.get("/me")
def me(u=Depends(current_user)):
    return {"id": u["id"], "telegram_user_id": u["telegram_user_id"], "name": u["name"], "lang": u["lang"],
            "notify": sorted(notify.wanted(u["notify"])), "notify_custom": u["notify"] is not None,
            "notify_kinds": list(config.NOTIFY_KINDS)}


class LangIn(BaseModel):
    lang: str


@router.put("/settings/lang")
def set_lang(body: LangIn, u=Depends(current_user)):
    """The user's language for the Mini App and the bot's messages (D-025); any code from static/i18n/index.json."""
    if body.lang not in i18n.codes():
        raise HTTPException(422, f"unknown language: {body.lang}")
    with pool.connection() as c:
        c.execute("update users set lang = %s where id = %s", (body.lang, u["id"]))
        c.commit()
    return {"ok": True, "lang": body.lang}


class NotifyIn(BaseModel):
    notify: list[NotifyKind] | None   # null = back to the default from the config


@router.put("/settings/notify")
def set_notify(body: NotifyIn, u=Depends(current_user)):
    kinds = None if body.notify is None else sorted(set(body.notify))
    with pool.connection() as c:
        c.execute("update users set notify = %s where id = %s", (kinds, u["id"]))
        c.commit()
    return {"ok": True, "notify": sorted(notify.wanted(kinds))}
