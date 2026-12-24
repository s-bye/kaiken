"""Test setup (R-028).

Unit tests run anywhere. Tests marked `db` need TEST_DATABASE_URL pointing at a Postgres database with `test` as
a separate word in its name (`test-db`, `tracker_test`): the schema there is dropped and rebuilt from the migrations once per run, and the data is cleared
before every test. Telegram is never called: `telegram.call` is replaced with a recorder.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from pathlib import Path
from urllib.parse import urlencode

import pytest

HERE = Path(__file__).resolve().parent
BOT_TOKEN = "123456:TEST-TOKEN"
WEBHOOK_SECRET = "test-webhook-secret"
DATA_KEY = "0f" * 32
OWNER, FRIEND, STRANGER = 111, 222, 999      # 111 and 222 are whitelisted in config.test.toml
TEST_DB = os.environ.get("TEST_DATABASE_URL", "")

# Must be set before any `app` module is imported: config and the pool read them at import.
os.environ.update({"TRACKER_CONFIG": str(HERE / "config.test.toml"), "TG_TOKEN": BOT_TOKEN,
                   "TRACKER_WEBHOOK_SECRET": WEBHOOK_SECRET, "TRACKER_DATA_KEY": DATA_KEY})
for k in [k for k in os.environ if k.startswith("TRACKER_") and k not in
          ("TRACKER_CONFIG", "TRACKER_WEBHOOK_SECRET", "TRACKER_DATA_KEY")]:
    del os.environ[k]
if TEST_DB:
    import re
    from psycopg.conninfo import conninfo_to_dict
    if not re.search(r"(^|[_-])test([_-]|$)", str(conninfo_to_dict(TEST_DB).get("dbname", ""))):
        raise SystemExit("TEST_DATABASE_URL must name a test database (test-db, tracker_test): the tests drop its schema")
    os.environ["DATABASE_URL"] = TEST_DB


def pytest_collection_modifyitems(items):
    if TEST_DB:
        return
    skip = pytest.mark.skip(reason="TEST_DATABASE_URL is not set")
    for item in items:
        if "db" in item.keywords:
            item.add_marker(skip)


# ------------------------------------------------------------------ Telegram
def make_init_data(user_id: int = OWNER, auth_date: int | None = None, token: str = BOT_TOKEN, lang: str | None = None,
                   **extra) -> str:
    user = {"id": user_id, "first_name": "Тест", "username": "tester", **({"language_code": lang} if lang else {})}
    fields = {"auth_date": str(auth_date or int(time.time())), "query_id": "AAH-test",
              "user": json.dumps(user, ensure_ascii=False), **extra}
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    key = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(key, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


def auth(user_id: int = OWNER, lang: str | None = None) -> dict:
    return {"Authorization": f"tma {make_init_data(user_id, lang=lang)}"}


class TelegramRecorder:
    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.next_id = 1000
        self.fail: Exception | None = None

    def __call__(self, method: str, timeout: float = 10, **params):
        if self.fail:
            raise self.fail
        self.calls.append((method, params))
        if method == "sendMessage":
            self.next_id += 1
            return {"message_id": self.next_id, "chat": {"id": params["chat_id"]}}
        return True

    def of(self, method: str) -> list[dict]:
        return [p for m, p in self.calls if m == method]


@pytest.fixture
def tg(monkeypatch):
    from app import telegram
    rec = TelegramRecorder()
    monkeypatch.setattr(telegram, "call", rec)
    return rec


# ------------------------------------------------------------------ database and app
@pytest.fixture(scope="session")
def client():
    import psycopg
    with psycopg.connect(TEST_DB, autocommit=True) as c:
        c.execute("drop schema public cascade")
        c.execute("create schema public")
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as cl:   # the lifespan opens the pool and applies the migrations
        yield cl


@pytest.fixture
def db(client):
    """A clean database for every test (default categories and rules stay)."""
    from app.db import pool
    with pool.connection() as c:
        for sql in ("delete from outbox", "delete from transactions", "delete from raw_events", "delete from devices",
                    "delete from merchant_rules where user_id is not null",
                    "delete from categories where user_id is not null", "delete from users"):
            c.execute(sql)
        c.commit()
        yield c
        c.rollback()


def q(c, sql: str, *args):
    rows = c.execute(sql, args).fetchall()
    c.commit()
    return rows


@pytest.fixture
def device(client, db):
    """A device token issued in the Mini App to the owner (D-020)."""
    r = client.post("/api/devices", json={"name": "iPhone"}, headers=auth())
    assert r.status_code == 200, r.text
    return r.json()["token"]


def send(client, token: str, body: dict, event_id: str | None = None):
    body = {"shortcut_version": "1", "occurred_at": "2026-11-23T10:00:00+06:00", **body}
    if event_id:
        body["event_id"] = event_id
    return client.post("/shortcut/v1/events", content=json.dumps(body), headers={"Authorization": f"Bearer {token}"})


def wallet(amount: str = "450,00 сом", merchant: str = "Globus", card: str = "MBANK Visa") -> dict:
    return {"source": "wallet", "wallet": {"amount": amount, "merchant": merchant, "card": card, "name": "Тест"}}


def push(body: str = "Покупка 450,00 KGS Globus. Карта *1234. Остаток 1 000,00 KGS", title: str = "MBANK") -> dict:
    return {"source": "push", "push": {"title": title, "subtitle": "", "body": body, "app": "MBANK"}}


def run_worker() -> int:
    from app.db import pool
    from app.notify import process_once
    n = 0
    with pool.connection() as c:
        while process_once(c):
            n += 1
            assert n < 100, "the outbox doesn't drain"
    return n
