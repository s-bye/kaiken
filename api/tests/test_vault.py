"""Encrypted storage end to end (R-036, D-034): the app answers the same with and without it, the database shows
nothing, and `reseal` converts the stored rows both ways."""
from datetime import datetime
from zoneinfo import ZoneInfo

import psycopg
import pytest
from psycopg.rows import dict_row

from conftest import OWNER, TEST_DB, WEBHOOK_SECRET, auth, push, q, run_worker, send, wallet
from test_links import FROM_ME, TO_ME, at, ev, simbank

pytestmark = pytest.mark.db
TABLES = ("users", "devices", "raw_events", "transactions", "merchant_rules", "outbox", "note_prompts", "categories")
# whatever the scenario puts in and only its owner may read
SECRETS = ("Globus", "globus", "Beta", "beta", "Билет", "АЙБЕК", "Сидоров", "450.00", "5250.00", "2013.80",
           "подарок", "Шаурма", "1000.00", "непонятный", "Удалить")
MONTH = datetime.now(ZoneInfo("Asia/Bishkek")).strftime("%Y-%m")


@pytest.fixture
def encrypt(monkeypatch):
    from app import config
    return lambda on: monkeypatch.setattr(config.settings.database, "encrypt", on)


def bot(client, text: str, reply_to: int | None = None):
    msg = {"message_id": 5000, "from": {"id": OWNER, "language_code": "ru"}, "chat": {"id": OWNER, "type": "private"},
           "text": text, **({"reply_to_message": {"message_id": reply_to}} if reply_to else {})}
    r = client.post("/tg/webhook", json={"update_id": 1, "message": msg},
                    headers={"X-Telegram-Bot-Api-Secret-Token": WEBHOOK_SECRET})
    assert r.status_code == 200


def today(body: dict, hms: str) -> dict:
    return {**body, "occurred_at": at(hms)}


def fill(client, db, tg, device):
    """Every path that writes or compares sealed values."""
    api = lambda method, path, **kw: client.request(method, "/api" + path, headers=auth(), **kw)
    send(client, device, today(push(), "09:00:00"), event_id="p1")                        # Wallet + push merge (D-005)
    send(client, device, today(wallet(), "09:00:20"), event_id="w1")
    send(client, device, FROM_ME, event_id="in")                                          # own accounts, the balance (D-028)
    send(client, device, TO_ME, event_id="out")
    send(client, device, simbank("💸 13,80 c", "Beta Shop\nБаланс 2 000,00 c", "11:00:00"), event_id="bal")
    send(client, device, ev("MBANK", "MBANK", "Билет оплачен", "09:00:30"), event_id="notice")
    send(client, device, ev("MBANK", "MBANK", "непонятный текст 77 KGS", "12:00:00"), event_id="odd")
    send(client, device, today(wallet("120,00 сом", "Beta Shop"), "12:30:00"), event_id="w2")
    api("POST", "/transactions", json={"amount": "99.90", "merchant": "Beta Shop", "note": "подарок", "occurred_at": at("13:00:00")})
    gone = api("POST", "/transactions", json={"amount": "7", "merchant": "Удалить", "occurred_at": at("13:10:00")}).json()["id"]
    db.execute("update transactions set tg_chat_id = %s, tg_message_id = 77 where id = %s", (OWNER, gone))
    db.commit()
    assert api("DELETE", f"/transactions/{gone}").status_code == 200
    beta = next(t for t in api("GET", f"/transactions?month={MONTH}&q=BETA").json() if t["amount"] == 120)
    rule = {"category_id": q(db, "select id from categories where code = 'clothing'")[0]["id"], "apply_rule": True}
    assert api("PATCH", f"/transactions/{beta['id']}", json=rule).json()["rule_applied_to"] >= 1
    assert api("PATCH", f"/transactions/{beta['id']}", json=rule).json()["ok"]             # the rule again: no second row
    api("PATCH", f"/transactions/{beta['id']}", json={"note": "подарок", "amount": "121.50"})
    bot(client, "350 Шаурма")
    bot(client, "с сыром", reply_to=tg.next_id)
    # a typed expense is stamped with the current time: the same one in every run, so the answers can be compared
    db.execute("update transactions set occurred_at = %s where tg_message_id = %s", (at("08:00:00"), tg.next_id))
    db.commit()


def answers(client, tg) -> dict:
    """Everything a user can read, from the Mini App and the bot."""
    get = lambda path: client.get("/api" + path, headers=auth()).json()
    ids = [t["id"] for t in get(f"/transactions?month={MONTH}&status=all")]
    tg.calls.clear()
    bot(client, "/month")
    link = client.get(f"/api/export-link?month={MONTH}", headers=auth()).json()["url"].replace("https://tracker.test", "")
    drop = lambda t: {k: v for k, v in t.items() if k not in ("confirmed_at", "received_at")}
    return {"list": [drop(get(f"/transactions/{i}")) for i in ids],
            "raw": [drop(client.get(f"/api/transactions/{i}/raw", headers=auth()).json()) for i in ids],
            "found": [t["id"] for t in get(f"/transactions?month={MONTH}&q=beta")],
            "note": [t["id"] for t in get(f"/transactions?month={MONTH}&q=ПОДАР")],
            "inbox": [drop(t) for t in get("/transactions?status=unparsed")],
            "summary": get(f"/summary?month={MONTH}"), "csv": client.get(link).text,
            "bot": [p["text"] for p in tg.of("sendMessage")]}


def clean(db, tg):
    db.execute("truncate transactions, raw_events, outbox, note_prompts restart identity")   # the same ids in both runs
    db.execute("delete from merchant_rules where user_id is not null")
    db.commit()
    tg.calls.clear()
    tg.next_id = 1000


def dump(db) -> str:
    """What `select *` shows, bytea as hex."""
    return "\n".join(r["x"] for t in TABLES for r in q(db, f"select x::text as x from {t} x"
                     + (" where user_id is not null" if t == "merchant_rules" else "")))


def reseal():
    """As `app.cli reseal` does it, on a connection of its own."""
    from app.cli import do_reseal
    with psycopg.connect(TEST_DB, row_factory=dict_row) as c:
        do_reseal(c)


def test_the_app_answers_the_same_and_the_database_shows_nothing(client, db, tg, device, encrypt):
    clean(db, tg)
    fill(client, db, tg, device)
    plain_text, plain = dump(db), answers(client, tg)
    clean(db, tg)
    encrypt(True)
    fill(client, db, tg, device)
    sealed = answers(client, tg)
    for part in plain:
        assert sealed[part] == plain[part], part

    # the scenario is worth comparing, and the search for leaks can find one
    assert plain["found"] and plain["note"] and plain["inbox"] and plain["summary"]["top_merchants"]
    assert any(t["pair_id"] for t in plain["list"]) and any(t["status"] == "duplicate" for t in plain["list"])
    assert any(t["note"] == "с сыром" for t in plain["list"])
    assert [s for s in SECRETS if s not in plain_text and s not in ("beta", "globus")] == []
    assert [s for s in SECRETS if s in dump(db)] == []
    assert "\\u0" not in dump(db)      # no escaped text either

    assert client.post("/api/reparse", headers=auth()).json()["reparsed"] > 0
    encrypted_after = answers(client, tg)
    clean(db, tg)
    encrypt(False)
    fill(client, db, tg, device)
    client.post("/api/reparse", headers=auth())
    assert encrypted_after == answers(client, tg)


def test_reseal_encrypts_the_old_rows_and_brings_them_back(client, db, tg, device, encrypt):
    clean(db, tg)
    fill(client, db, tg, device)
    before = answers(client, tg)
    raw_before = q(db, "select id, payload from raw_events order by id")
    encrypt(True)
    assert answers(client, tg) == before      # plain rows are still read after the switch
    db.commit()
    reseal()
    assert answers(client, tg) == before
    assert [s for s in SECRETS if s in dump(db)] == []
    # the planner statistics keep sample values too
    stats = "\n".join(str(r) for r in q(db, "select * from pg_stats where schemaname = 'public' and tablename = any(%s)",
                                       ["raw_events", "transactions", "outbox"]))
    assert [s for s in SECRETS if s in stats] == []
    db.commit()
    reseal()                                  # a second run finds nothing to do
    assert answers(client, tg) == before
    encrypt(False)
    db.commit()
    reseal()
    assert answers(client, tg) == before
    assert q(db, "select id, payload from raw_events order by id") == raw_before
    assert q(db, "select count(*) as n from transactions where enc is not null")[0]["n"] == 0


def test_a_deleted_operation_reaches_the_chat(client, db, tg, device, encrypt):
    encrypt(True)
    send(client, device, wallet(), event_id="e")
    run_worker()
    tx = q(db, "select id from transactions")[0]["id"]
    client.delete(f"/api/transactions/{tx}", headers=auth())
    assert "Globus" not in str(q(db, "select payload from outbox"))
    run_worker()
    assert "Globus" in tg.of("editMessageText")[-1]["text"]


def test_another_key_stops_the_start_and_reseal(client, db, device, encrypt, monkeypatch):
    from app import config, vault
    encrypt(True)
    send(client, device, push(), event_id="e")
    vault.check(db)
    monkeypatch.setenv("TRACKER_DATA_KEY", "ab" * 32)
    with pytest.raises(config.ConfigError, match="does not open"):
        vault.check(db)
    encrypt(False)
    with pytest.raises(config.ConfigError):
        reseal()
    db.rollback()
    assert q(db, "select count(*) as n from raw_events where enc is not null")[0]["n"] == 1


def test_a_row_is_plain_or_sealed_never_both(client, db, device, encrypt):
    encrypt(True)
    send(client, device, push(), event_id="e")
    for sql in ("update transactions set merchant = 'Globus'", "update raw_events set payload = '{}'"):
        with pytest.raises(psycopg.errors.CheckViolation):
            db.execute(sql)
        db.rollback()
