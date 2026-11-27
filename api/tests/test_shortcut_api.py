"""Shortcut API v1 contract (invariant 1, D-020)."""
import json
from decimal import Decimal

import pytest

from conftest import auth, push, q, send, wallet

pytestmark = pytest.mark.db


def test_ping(client, device):
    r = client.get("/shortcut/v1/ping", headers={"Authorization": f"Bearer {device}"})
    assert r.json() == {"ok": True, "device": "iPhone"}


def test_the_short_address_serves_the_same_v1(client, db, device):
    """/api/v1 is the address the shortcuts are built with; /shortcut/v1 stays (invariant 1)."""
    h = {"Authorization": f"Bearer {device}"}
    assert client.get("/api/v1/ping", headers=h).json() == {"ok": True, "device": "iPhone"}
    body = {"shortcut_version": "1", "event_id": "a1", **push()}
    r = client.post("/api/v1/events", content=json.dumps(body), headers=h).json()
    assert r["ok"] and r["amount"] == "450.00"
    assert client.get("/api/v1/ping").json() == {"ok": False, "error": "unauthorized"}


@pytest.mark.parametrize("header", ["", "Bearer nope", "Bearer abc.def", "Basic x"])
def test_ping_unauthorized_is_json_with_ok_false(client, db, header):
    r = client.get("/shortcut/v1/ping", headers={"Authorization": header})
    assert r.json() == {"ok": False, "error": "unauthorized"}


def test_push_event_becomes_a_transaction(client, db, device):
    r = send(client, device, push(), event_id="e1").json()
    assert r["ok"] and not r["duplicate"] and r["status"] == "parsed" and r["amount"] == "450.00"
    rows = q(db, "select status, amount, bank from transactions")
    assert [(x["status"], str(x["amount"]), x["bank"]) for x in rows] == [("parsed", "450.00", "MBANK")]


def test_unknown_push_fields_are_accepted(client, db, device):
    """v1 only grows (invariant 1): a sender may add fields the server does not know yet."""
    body = {"source": "push", "event_id": "x-0123", "occurred_at": "2026-11-26T12:30:00+06:00",
            "shortcut_version": "2.0",
            "push": {"app": "MBANK", "package": "kg.example.bank", "title": "MBANK", "subtitle": "",
                     "body": "Покупка: 450 KGS\nKafe Test\nБаланс: 1 000 KGS"}}
    r = client.post("/api/v1/events", content=json.dumps(body), headers={"Authorization": f"Bearer {device}"}).json()
    assert r["ok"] and r["status"] == "parsed" and r["amount"] == "450.00"
    assert q(db, "select bank from transactions")[0]["bank"] == "MBANK"
    assert q(db, "select shortcut_version from devices")[0]["shortcut_version"] == "2.0"


def test_resend_with_the_same_event_id_is_idempotent(client, db, device):
    send(client, device, push(), event_id="same")
    assert send(client, device, push(), event_id="same").json() == {"ok": True, "duplicate": True}
    assert q(db, "select count(*) as n from transactions")[0]["n"] == 1
    assert q(db, "select count(*) as n from raw_events")[0]["n"] == 1


def test_wallet_and_push_merge_into_one_operation(client, db, device):
    send(client, device, wallet(), event_id="w")
    send(client, device, push(), event_id="p")
    rows = q(db, "select source, status, card from transactions order by id")
    assert [(r["source"], r["status"]) for r in rows] == [("wallet", "parsed"), ("push", "duplicate")]
    assert rows[0]["card"] == "*1234"   # filled from the push (D-005)


def test_wallet_and_a_simbank_push_merge(client, db, device):
    """The Simbank push comes up to a minute after Apple Pay, its amount is "‎💸 17 c̲" with invisible marks."""
    send(client, device, wallet("KGS 17,00", "Tulpar-Card", "Simbank Visa Black"), event_id="w")
    body = {"source": "push", "occurred_at": "2026-11-23T10:00:37+06:00",
            "push": {"title": "‎💸 17 c̲", "subtitle": "", "body": "‎Тулпар\nБаланс 1 979,80 c̲",
                     "app": "Simbank"}}
    send(client, device, body, event_id="p")
    rows = q(db, "select source, status, amount, balance, merchant from transactions order by id")
    assert [(r["source"], r["status"]) for r in rows] == [("wallet", "parsed"), ("push", "duplicate")]
    assert rows[0]["balance"] == Decimal("1979.80") and rows[0]["merchant"] == "Tulpar-Card"


@pytest.mark.parametrize("body, msg", [
    (b"not json", "not valid JSON"),
    (b"[1]", "JSON object"),
    (json.dumps({"source": "sms"}).encode(), "source"),
    (json.dumps({"source": "push", "push": "x"}).encode(), "must be an object"),
])
def test_invalid_body(client, db, device, body, msg):
    r = client.post("/shortcut/v1/events", content=body, headers={"Authorization": f"Bearer {device}"}).json()
    assert r["ok"] is False and r["error"] == "bad_request" and msg in r["message"]


def test_rotated_token_stops_working_and_data_stays(client, db, device):
    send(client, device, push(), event_id="before")
    dev_id = device.split(".")[0]
    new = client.post(f"/api/devices/{dev_id}/rotate", headers=auth()).json()["token"]
    assert send(client, device, push(), event_id="old").json()["error"] == "unauthorized"
    assert send(client, new, push(), event_id="new").json()["ok"] is True
    assert q(db, "select count(*) as n from transactions")[0]["n"] == 2
