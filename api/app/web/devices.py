"""Device tokens for the shortcuts (D-020): issue, rotate, rename, unlink."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..db import pool
from ..security import new_token, sha256
from .auth import current_user

router = APIRouter()


class DeviceIn(BaseModel):
    name: str = Field(default="iPhone", max_length=40)


@router.post("/devices")
def add_device(body: DeviceIn, u=Depends(current_user)):
    """Issue a device token for the shortcuts (D-020). It is shown once; only the secret's sha256 is stored (D-008)."""
    dev_id, secret = new_token(16), new_token(32)
    name = body.name.strip() or "iPhone"
    with pool.connection() as c:
        c.execute("insert into devices (id, secret_hash, user_id, name) values (%s, %s, %s, %s)",
                  (dev_id, sha256(secret), u["id"], name))
        c.commit()
    return {"id": dev_id, "name": name, "token": f"{dev_id}.{secret}"}


@router.post("/devices/{device_id}/rotate")
def rotate_device(device_id: str, u=Depends(current_user)):
    """A new secret: the old token stops working, the device's data stays (D-020)."""
    secret = new_token(32)
    with pool.connection() as c:
        n = c.execute("update devices set secret_hash = %s where id = %s and user_id = %s",
                      (sha256(secret), device_id, u["id"])).rowcount
        c.commit()
    if not n:
        raise HTTPException(404, "устройство не найдено")
    return {"id": device_id, "token": f"{device_id}.{secret}"}


@router.get("/devices")
def devices(u=Depends(current_user)):
    with pool.connection() as c:
        return c.execute("""select id, name, kinds, shortcut_version, created_at, last_seen_at,
                              (select count(*) from raw_events e where e.device_id = d.id) as events
                            from devices d where user_id = %s order by created_at""", (u["id"],)).fetchall()


class DevicePatch(BaseModel):
    name: str | None = None


@router.patch("/devices/{device_id}")
def rename_device(device_id: str, body: DevicePatch, u=Depends(current_user)):
    with pool.connection() as c:
        c.execute("update devices set name = %s where id = %s and user_id = %s", (body.name, device_id, u["id"]))
        c.commit()
    return {"ok": True}


@router.delete("/devices/{device_id}")
def unlink_device(device_id: str, u=Depends(current_user)):
    """Unlink: deletes the device. Known bug: FK cascades also delete its raw_events and transactions (R-025)."""
    with pool.connection() as c:
        c.execute("delete from devices where id = %s and user_id = %s", (device_id, u["id"]))
        c.commit()
    return {"ok": True}
