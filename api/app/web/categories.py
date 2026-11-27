"""Categories: the defaults (with codes, D-026) and the user's own."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from ..db import pool
from .auth import current_user

router = APIRouter()


@router.get("/categories")
def categories(u=Depends(current_user)):
    with pool.connection() as c:
        return c.execute("""select id, name, code, emoji, color, user_id is not null as custom from categories
                            where user_id is null or user_id = %s order by sort, name""", (u["id"],)).fetchall()


class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    emoji: str | None = None
    color: str | None = "#90a4ae"


@router.post("/categories")
def add_category(body: CategoryIn, u=Depends(current_user)):
    with pool.connection() as c:
        row = c.execute("insert into categories (user_id, name, emoji, color, sort) values (%s,%s,%s,%s,95) returning id",
                        (u["id"], body.name.strip(), body.emoji, body.color)).fetchone()
        c.commit()
    return row
