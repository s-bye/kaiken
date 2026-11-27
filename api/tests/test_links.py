"""One bank action, several events (D-028): a transfer between own accounts, a notice push, the direction from
the balance. Texts follow the real formats (tests/test_parser_unit.py), names are made up."""
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from conftest import auth, q, run_worker, send

pytestmark = pytest.mark.db
TZ = ZoneInfo("Asia/Bishkek")
SOM = "c̲"


def at(hms: str) -> str:
    return f"{datetime.now(TZ).date().isoformat()}T{hms}+06:00"      # today, so /month and the summary see it


def ev(app: str, title: str, body: str, when: str) -> dict:
    return {"source": "push", "occurred_at": at(when),
            "push": {"title": title, "subtitle": "", "body": body, "app": app}}


def simbank(title: str, body: str, when: str) -> dict:
    return ev("Simbank", f"‎{title.replace('c', SOM)}", f"‎{body.replace(' c', ' ' + SOM)}", when)


def obank(title: str, body: str, when: str) -> dict:
    return ev("Мой О! + Банк", title, body, when)


TO_ME = simbank("💸 5 250 c", "АЙБЕК Т.\nБаланс 2 013,80 c", "10:00:46")
FROM_ME = obank("O!Bank", "Входящий платеж на 5250.00 KGS от Сидоров Б. В.", "10:00:43")


def rows(db):
    return q(db, "select * from transactions order by id")


# ------------------------------------------------------------------ own accounts
def test_a_transfer_between_own_accounts_is_a_pair(client, db, device):
    send(client, device, FROM_ME, event_id="in")
    send(client, device, TO_ME, event_id="out")
    a, b = rows(db)
    assert (a["direction"], b["direction"]) == ("in", "out")
    assert (a["pair_id"], b["pair_id"]) == (b["id"], a["id"])


def test_an_obank_payment_to_a_person_pairs_with_simbank_money_in(client, db, device):
    """O!Bank writes a transfer to oneself as "оплачено, Сервис: <name>"; Simbank gets it 28 s later with 🤑."""
    send(client, device, obank("2000.00 сом оплачено", "Сервис: Иван П.", "15:04:27"), event_id="out")
    send(client, device, simbank("🤑 2 000 c", "ИВАНОВ И. П.\nELQR\nБаланс 2 035,98 c", "15:04:55"), event_id="in")
    out, inc = rows(db)
    assert (out["kind"], inc["kind"]) == ("transfer", "transfer")
    assert (out["pair_id"], inc["pair_id"]) == (inc["id"], out["id"])


def test_obank_to_mbank_pairs_with_the_top_up(client, db, device):
    """MBANK reports the incoming side 2 s before O!Bank reports the payment, as a top-up."""
    send(client, device, ev("MBANK", "", "Пополнение: 100 KGS\nCash-in\nОтправитель: ИВАНОВ И. П.\nСчёт: *1234\n",
                            "15:12:35"), event_id="in")
    send(client, device, obank("100.00 сом оплачено", "Сервис: Иван П.", "15:12:37"), event_id="out")
    inc, out = rows(db)
    assert (inc["kind"], out["kind"]) == ("topup", "transfer")
    assert (inc["pair_id"], out["pair_id"]) == (out["id"], inc["id"])


def test_own_transfers_are_neither_spending_nor_income(client, db, device):
    send(client, device, FROM_ME, event_id="in")
    send(client, device, TO_ME, event_id="out")
    s = client.get("/api/summary", headers=auth()).json()
    assert s["totals"] == []


@pytest.mark.parametrize("other", [
    obank("O!Bank", "Входящий платеж на 5000.00 KGS от Сидоров Б. В.", "10:00:43"),      # another amount
    obank("O!Bank", "Входящий платеж на 5250.00 KGS от Сидоров Б. В.", "10:05:00"),      # too far in time
    simbank("🤑 5 250 c", "Петрова А.Б.\nБаланс 7 263,80 c", "10:00:43"),                 # the same bank
])
def test_not_a_pair(client, db, device, other):
    send(client, device, other, event_id="in")
    send(client, device, TO_ME, event_id="out")
    assert all(r["pair_id"] is None for r in rows(db))


def test_one_message_for_the_pair(client, db, device, tg):
    client.put("/api/settings/notify", json={"notify": ["expense", "income", "transfer"]}, headers=auth())
    send(client, device, FROM_ME, event_id="in")
    send(client, device, TO_ME, event_id="out")
    run_worker()
    [m] = tg.of("sendMessage")
    assert "Перевод между своими счетами" in m["text"] and "Simbank → O!Bank" in m["text"] and "5 250" in m["text"]
    data = [b.get("callback_data") for row in m["reply_markup"]["inline_keyboard"] for b in row]
    out = [r for r in rows(db) if r["direction"] == "out"][0]
    assert f"u:{out['id']}" in data and out["tg_message_id"] == 1001


def test_a_message_sent_before_the_pairing_is_taken_over(client, db, device, tg):
    client.put("/api/settings/notify", json={"notify": ["expense", "income", "transfer"]}, headers=auth())
    send(client, device, FROM_ME, event_id="in")
    run_worker()                                            # the incoming transfer got its own message
    send(client, device, TO_ME, event_id="out")
    run_worker()
    assert len(tg.of("sendMessage")) == 1                    # no second message: the first one is redrawn
    assert "Simbank → O!Bank" in tg.of("editMessageText")[-1]["text"]
    inc, out = rows(db)
    assert inc["tg_message_id"] is None and out["tg_message_id"] is not None


def test_not_my_transfer_splits_the_pair(client, db, device, tg):
    from test_bot import press
    send(client, device, FROM_ME, event_id="in")
    send(client, device, TO_ME, event_id="out")
    out = [r for r in rows(db) if r["direction"] == "out"][0]
    press(client, f"u:{out['id']}", 1001)
    assert all(r["pair_id"] is None and r["edited"] for r in rows(db))
    assert tg.of("answerCallbackQuery")[-1]["text"] == "Разделено на две операции"
    client.post("/api/reparse", headers=auth())              # edited by hand: not linked again
    assert all(r["pair_id"] is None for r in rows(db))


def test_reject_removes_both_halves(client, db, device, tg):
    from test_bot import press
    send(client, device, FROM_ME, event_id="in")
    send(client, device, TO_ME, event_id="out")
    out = [r for r in rows(db) if r["direction"] == "out"][0]
    press(client, f"r:{out['id']}", 1001)
    assert rows(db) == []


# ------------------------------------------------------------------ notices
PAID = obank("5250.00 сом оплачено", "Сервис: O!Travel", "10:01:31")
TICKET = obank("Билет оплачен", "Желаем приятного полёта", "10:01:21")


@pytest.mark.parametrize("order", [("notice", "paid"), ("paid", "notice")])
def test_a_notice_becomes_the_payments_note(client, db, device, order):
    for name in order:
        send(client, device, TICKET if name == "notice" else PAID, event_id=name)
    paid = q(db, "select * from transactions where status = 'parsed'")[0]
    assert paid["note"] == "Билет оплачен" and paid["merchant"] == "O!Travel"


def test_a_notice_skips_an_incoming_transfer(client, db, device):
    send(client, device, FROM_ME, event_id="in")       # 38 s before the notice, but money in
    send(client, device, TICKET, event_id="notice")
    send(client, device, PAID, event_id="paid")
    by = {r["direction"]: r for r in q(db, "select * from transactions where status = 'parsed'")}
    assert by["in"]["note"] is None and by["out"]["note"] == "Билет оплачен"


def test_an_ad_is_not_a_notice(client, db, device):
    send(client, device, obank("🛒 Кешбэк до 7% с «Бирге+»", "Откройте карту «Бирге+»", "10:01:25"), event_id="ad")
    send(client, device, PAID, event_id="paid")
    assert q(db, "select note from transactions where status = 'parsed'")[0]["note"] is None


# ------------------------------------------------------------------ direction from the balance
def test_the_balance_says_money_came_in(client, db, device):
    """A Simbank push with a purchase emoji, but the balance grew by the amount: it is money in."""
    send(client, device, simbank("🍞 250,88 c", "Азия\nБаланс 1 310,80 c", "10:00:00"), event_id="1")
    send(client, device, simbank("🍞 470 c", "Петрова А.Б.\nБаланс 1 780,80 c", "10:10:00"), event_id="2")
    t = rows(db)[-1]
    assert (t["direction"], t["amount"], t["category_id"]) == ("in", Decimal("470.00"), None)


def test_the_balance_confirms_a_purchase(client, db, device):
    send(client, device, simbank("🍞 250,88 c", "Азия\nБаланс 1 310,80 c", "10:00:00"), event_id="1")
    send(client, device, simbank("💸 17 c", "Тулпар\nБаланс 1 293,80 c", "10:10:00"), event_id="2")
    assert (rows(db)[-1]["direction"], rows(db)[-1]["kind"]) == ("out", "purchase")
