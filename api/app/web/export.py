"""CSV export through a short-lived signed link: `WebApp.downloadFile` can't send the Authorization header."""
from __future__ import annotations

import csv
import hmac
import io
import time
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Response

from .. import config, i18n
from ..db import pool
from ..security import sign
from .auth import current_user
from .summary import month_range
from .transactions import transactions

router = APIRouter()
EXPORT_LINK_TTL = 300


@router.get("/export-link")
def export_link(month: str | None = None, u=Depends(current_user)):
    """A short-lived signed URL: `WebApp.downloadFile` can't send the Authorization header."""
    m = month_range(month)[0].strftime("%Y-%m")
    exp = int(time.time()) + EXPORT_LINK_TTL
    sig = sign(config.bot_token(), u["id"], m, exp)
    return {"url": f"{config.settings.server.public_url}/api/export.csv?month={m}&uid={u['id']}&exp={exp}&sig={sig}",
            "file_name": f"tracker-{m}.csv"}


@router.get("/export.csv")
def export_csv(month: str, uid: int, exp: int, sig: str):
    if exp < time.time() or not hmac.compare_digest(sig, sign(config.bot_token(), uid, month, exp)):
        raise HTTPException(403, "ссылка устарела — выгрузите ещё раз")
    tz = ZoneInfo(config.settings.server.tz_display)
    rows = transactions(month=month, status="parsed", u={"id": uid}, limit=1000)
    with pool.connection() as c:
        lang = (c.execute("select lang from users where id = %s", (uid,)).fetchone() or {}).get("lang")
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow([i18n.t(lang, f"csv.{k}") for k in
                ("date", "bank", "card", "direction", "kind", "amount", "currency", "merchant", "category", "note")])
    for r in rows:
        w.writerow([r["occurred_at"].astimezone(tz).strftime("%Y-%m-%d %H:%M"), r["bank"], r["card"], r["direction"], r["kind"],
                    r["amount"], r["currency"], r["merchant"], i18n.category_name(lang, r["category_code"], r["category"]),
                    r["note"]])
    return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename=tracker-{month or 'month'}.csv"})
