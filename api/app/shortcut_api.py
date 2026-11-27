"""Shortcut API v1 — the contract our iOS Shortcuts call (D-020).

"Get Contents of URL" gives the shortcut no reliable HTTP status and Shortcuts has no try/catch, so the shortcut
branches only on the JSON body: success is `{"ok": true, ...}`, failure is `{"ok": false, "error": ...}`.
v1 only gets additive changes (invariant 1); anything else goes to /shortcut/v2.
The same v1 is also served at /api/v1 — the short address the shortcuts are built with (D-020).
No external network calls on this path (invariant 7).
"""
from __future__ import annotations

import json

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from . import config
from .db import pool
from .security import check_sha
from .services import ingest

router = APIRouter(prefix="/shortcut/v1")
SOURCES = ("push", "wallet")


def fail(status: int, error: str, message: str | None = None) -> JSONResponse:
    body = {"ok": False, "error": error}
    if message:
        body["message"] = message
    return JSONResponse(body, status)


def auth_device(c, header: str) -> dict | None:
    """`Bearer <device_id>.<secret>`; the secret is checked against its sha256 (D-008)."""
    if header[:7].lower() != "bearer ":
        return None
    dev_id, _, secret = header[7:].strip().partition(".")
    if not dev_id or not secret:
        return None
    row = c.execute("select id, user_id, name, secret_hash from devices where id = %s", (dev_id,)).fetchone()
    return row if row and check_sha(secret, row["secret_hash"]) else None


@router.get("/ping")
def ping(request: Request):
    with pool.connection() as c:
        dev = auth_device(c, request.headers.get("authorization", ""))
        if not dev:
            return fail(401, "unauthorized")
        c.execute("update devices set last_seen_at = now() where id = %s", (dev["id"],))
        c.commit()
    return {"ok": True, "device": dev["name"]}


def handle_event(header: str, raw: bytes):
    with pool.connection() as c:
        dev = auth_device(c, header)
        if not dev:
            return fail(401, "unauthorized")
        if len(raw) > config.settings.server.shortcut_max_body:
            return fail(400, "bad_request", "body is larger than 32 KB")
        try:
            body = json.loads(raw)
        except ValueError:
            return fail(400, "bad_request", "body is not valid JSON")
        if not isinstance(body, dict):
            return fail(400, "bad_request", "body must be a JSON object")
        source = body.get("source")
        if source not in SOURCES:
            return fail(400, "bad_request", "source must be 'push' or 'wallet'")
        if not isinstance(body.get(source), dict):
            return fail(400, "bad_request", f"'{source}' must be an object")
        res = ingest(c, dev, body)
        c.commit()
    if res["duplicate"]:
        return {"ok": True, "duplicate": True}
    return {"ok": True, "duplicate": False, "status": res["status"], "amount": res["amount"],
            "currency": res["currency"], "merchant": res["merchant"]}


@router.post("/events")
async def events(request: Request):
    raw = await request.body()
    # the DB layer is sync (D-003): keep it off the event loop
    return await run_in_threadpool(handle_event, request.headers.get("authorization", ""), raw)


# /api/v1/ping and /api/v1/events: the same endpoints at the short address. The Mini App's /api/* routes are
# separate (Telegram initData); these take only the device token.
short_router = APIRouter(prefix="/api/v1")
short_router.add_api_route("/ping", ping, methods=["GET"])
short_router.add_api_route("/events", events, methods=["POST"])
