"""Quick summaries in the bot (R-032): periods, totals, the period buttons."""
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.bot.digest import window
from conftest import OWNER, STRANGER, WEBHOOK_SECRET, push, q, send, wallet

TZ = ZoneInfo("Asia/Bishkek")


def at(*a) -> datetime:
    return datetime(*a, tzinfo=TZ)


# ------------------------------------------------------------------ periods (no database)
def test_today_is_compared_with_yesterday_by_this_time():
    w = window("today", at(2026, 11, 23, 15, 30))
    assert (w.start, w.prev_start, w.prev_end) == (at(2026, 11, 23), at(2026, 11, 22), at(2026, 11, 22, 15, 30))


def test_week_starts_on_monday():
    w = window("week", at(2026, 11, 26, 10, 0))           # Thursday
    assert (w.start, w.prev_start, w.prev_end) == (at(2026, 11, 23), at(2026, 11, 16), at(2026, 11, 19, 10, 0))


def test_month_and_the_january_turn():
    w = window("month", at(2026, 11, 23, 12, 0))
    assert (w.start, w.prev_start, w.prev_end) == (at(2026, 11, 1), at(2026, 10, 1), at(2026, 10, 23, 12, 0))
    w = window("month", at(2027, 1, 5, 9, 0))
    assert (w.start, w.prev_start) == (at(2027, 1, 1), at(2026, 12, 1))


def test_a_longer_month_is_cut_at_the_previous_months_end():
    w = window("month", at(2027, 3, 31, 20, 0))
    assert (w.prev_start, w.prev_end) == (at(2027, 2, 1), at(2027, 3, 1))


# ------------------------------------------------------------------ in the bot
def hook(client, update: dict):
    return client.post("/tg/webhook", json=update, headers={"X-Telegram-Bot-Api-Secret-Token": WEBHOOK_SECRET})


def say(client, text: str, user: int = OWNER, lang: str | None = None):
    sender = {"id": user, **({"language_code": lang} if lang else {})}
    return hook(client, {"update_id": 1, "message": {"text": text, "from": sender, "chat": {"id": user}}})


@pytest.mark.db
def test_today_lists_spending_by_category(client, db, tg):
    say(client, "350 кафе")
    say(client, "1200 такси")
    say(client, "150 кафе")
    say(client, "+50000 зарплата")
    say(client, "$20 Spotify")
    say(client, "900 такси вчера")
    tg.calls.clear()
    say(client, "/today")
    [m] = tg.of("sendMessage")
    text = m["text"]
    assert "Потрачено: <b>1 700 KGS</b> · операций: 3" in text
    assert "Транспорт и такси — 1 200" in text and "Кафе и рестораны — 500" in text
    assert text.index("Транспорт") < text.index("Кафе")          # the biggest first
    assert "Поступления: +50 000 KGS" in text and "Ещё в других валютах: 20 USD" in text
    assert "Вчера к этому времени" in text
    buttons = m["reply_markup"]["inline_keyboard"]
    assert [b["callback_data"] for b in buttons[0]] == ["p:today", "p:week", "p:month"]
    assert buttons[0][0]["text"].startswith("• ")


@pytest.mark.db
def test_unparsed_and_duplicates_are_not_counted(client, db, device, tg):
    now = {"occurred_at": datetime.now(TZ).isoformat()}        # the fixtures' fixed date may be outside the month
    send(client, device, {**push(), **now}, event_id="p")
    send(client, device, {**wallet(), **now}, event_id="w")   # merged with the push: one 450
    send(client, device, {**push(body="Непонятное уведомление 999 KGS"), **now}, event_id="u")
    say(client, "/month")
    text = tg.of("sendMessage")[-1]["text"]
    assert "Потрачено: <b>450 KGS</b> · операций: 1" in text
    assert "Ждут разбора: 1" in text


@pytest.mark.db
def test_period_button_edits_the_summary(client, db, tg):
    say(client, "350 кафе", lang="en")
    say(client, "/today")
    msg_id = len(tg.of("sendMessage")) + 1000
    tg.calls.clear()
    hook(client, {"update_id": 2, "callback_query": {"id": "cq", "from": {"id": OWNER}, "data": "p:month",
                                                     "message": {"message_id": msg_id, "chat": {"id": OWNER}}}})
    [e] = tg.of("editMessageText")
    assert e["message_id"] == msg_id and "Month" in e["text"] and "Spent: <b>350 KGS</b>" in e["text"]
    assert e["reply_markup"]["inline_keyboard"][0][2]["text"] == "• Month"
    assert tg.of("answerCallbackQuery")


@pytest.mark.db
def test_empty_period_and_a_stranger(client, db, tg):
    say(client, "/week")
    assert "Трат пока нет." in tg.of("sendMessage")[0]["text"]
    tg.calls.clear()
    say(client, "/today", user=STRANGER)
    assert "Нет доступа" in tg.of("sendMessage")[0]["text"]
    hook(client, {"update_id": 3, "callback_query": {"id": "cq", "from": {"id": STRANGER}, "data": "p:today",
                                                     "message": {"message_id": 5, "chat": {"id": STRANGER}}}})
    assert not tg.of("editMessageText")
    assert q(db, "select count(*) as n from users where telegram_user_id = %s", STRANGER)[0]["n"] == 0
