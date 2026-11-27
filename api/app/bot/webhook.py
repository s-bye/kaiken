"""POST /tg/webhook. Telegram only knows that the update was delivered when we answer 200, so the handler never fails
the request: errors are logged. Every update gets one timing line (its kind, never its text).
"""
from __future__ import annotations

import hmac
import logging
import time

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from .. import config
from . import callbacks, commands, digest, entry, notes

log = logging.getLogger("tracker.bot")
router = APIRouter()


@router.post("/tg/webhook")
async def webhook(request: Request):
    secret = config.webhook_secret()
    got = request.headers.get("x-telegram-bot-api-secret-token", "")
    if not secret or not hmac.compare_digest(got.encode(), secret.encode()):
        return JSONResponse({"ok": False}, 403)
    try:
        update = await request.json()
    except ValueError:
        return {"ok": True}
    started = time.monotonic()
    try:
        await run_in_threadpool(handle_update, update)
    except Exception:
        log.exception("update %s failed", update.get("update_id") if isinstance(update, dict) else "?")
    log.info("update %s handled in %.0f ms", describe(update), (time.monotonic() - started) * 1000)
    return {"ok": True}


def describe(update) -> str:
    """What kind of update it was, for the timing log; never the text."""
    if not isinstance(update, dict):
        return "?"
    if cq := update.get("callback_query"):
        return f"button {(cq.get('data') or '?').split(':')[0]}"
    text = ((update.get("message") or {}).get("text") or "").strip()
    if text.startswith("/"):
        return "command " + text.split()[0].split("@")[0][:20]
    return "text" if text else "other"



def handle_update(update: dict):
    if cq := update.get("callback_query"):
        callbacks.handle_callback(cq)
    elif (msg := update.get("message")) and (text := (msg.get("text") or "").strip()):
        command = text.split()[0].split("@")[0].lower() if text.startswith("/") else None
        if command == "/start":
            commands.handle_start(msg)
        elif command and command[1:] in digest.PERIODS:
            commands.handle_digest(msg, command[1:])
        elif command:
            commands.handle_help(msg)
        elif not notes.handle_reply(msg):
            entry.handle_entry(msg)
