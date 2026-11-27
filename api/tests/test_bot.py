"""Bot: notifications through the outbox, buttons, webhook (R-014, R-019, D-018, D-022)."""
from decimal import Decimal

import pytest

from app.telegram import TelegramError
from conftest import FRIEND, OWNER, STRANGER, WEBHOOK_SECRET, auth, push, q, run_worker, send, wallet

pytestmark = pytest.mark.db


def hook(client, update: dict, secret: str = WEBHOOK_SECRET):
    return client.post("/tg/webhook", json=update, headers={"X-Telegram-Bot-Api-Secret-Token": secret})


def press(client, data: str, message_id: int, user: int = OWNER):
    return hook(client, {"update_id": 1, "callback_query": {
        "id": "cq1", "from": {"id": user}, "data": data,
        "message": {"message_id": message_id, "chat": {"id": user}}}})


def one_tx(db) -> dict:
    rows = q(db, "select * from transactions where status <> 'duplicate'")
    assert len(rows) == 1
    return rows[0]


# ------------------------------------------------------------------ notifications
def test_ingestion_only_queues_and_the_worker_sends(client, db, device, tg):
    send(client, device, wallet(), event_id="w")
    assert tg.calls == []                                   # invariant 7: nothing is sent inside the request
    assert q(db, "select kind from outbox")[0]["kind"] == "tx_new"
    run_worker()
    [m] = tg.of("sendMessage")
    assert m["chat_id"] == OWNER and "−450 KGS" in m["text"] and "Globus" in m["text"]
    data = [b.get("callback_data") for row in m["reply_markup"]["inline_keyboard"] for b in row]
    t = one_tx(db)
    assert f"n:{t['id']}" in data and f"r:{t['id']}" in data and f"a:{t['id']}" not in data   # no Accept (D-032)
    assert (t["tg_chat_id"], t["tg_message_id"]) == (OWNER, 1001)


def test_notification_waits_for_the_delay(client, db, device, tg, monkeypatch):
    from app import config
    monkeypatch.setattr(config.settings.telegram, "notify_delay_sec", 60)
    send(client, device, wallet(), event_id="w")
    run_worker()
    assert tg.calls == []


def test_apple_pay_and_bank_push_give_one_message(client, db, device, tg):
    send(client, device, push(), event_id="p")
    send(client, device, wallet(), event_id="w")
    run_worker()
    [m] = tg.of("sendMessage")
    assert "*1234" in m["text"]   # the Wallet row with the card from the push


def test_late_wallet_event_adopts_the_push_message(client, db, device, tg):
    send(client, device, push(), event_id="p")
    run_worker()
    assert len(tg.of("sendMessage")) == 1
    send(client, device, wallet(), event_id="w")
    run_worker()
    assert len(tg.of("sendMessage")) == 1                    # no second message
    assert tg.of("editMessageText")[-1]["message_id"] == 1001
    assert one_tx(db)["tg_message_id"] == 1001


def test_kinds_follow_the_user_setting(client, db, device, tg):
    send(client, device, wallet("+200,00 сом", "Возврат"), event_id="refund")    # income: off by default
    run_worker()
    assert tg.of("sendMessage") == []
    client.put("/api/settings/notify", json={"notify": ["income"]}, headers=auth())
    send(client, device, wallet("+300,00 сом", "Возврат"), event_id="refund2")
    send(client, device, wallet("100,00 сом", "Cafe"), event_id="expense")      # expense: now off
    run_worker()
    [m] = tg.of("sendMessage")
    assert "+300 KGS" in m["text"]
    assert q(db, "select count(*) as n from outbox where done_at is null")[0]["n"] == 0


def test_unparsed_is_sent_with_the_raw_text(client, db, device, tg):
    send(client, device, push("Непонятное <сообщение> 999 KGS", title="Банк"), event_id="u")   # an amount, no kind
    run_worker()
    [m] = tg.of("sendMessage")
    assert "Не удалось разобрать" in m["text"] and "&lt;сообщение&gt;" in m["text"]


def test_telegram_error_is_retried_later(client, db, device, tg):
    tg.fail = TelegramError("Too Many Requests", 429, retry_after=30)
    send(client, device, wallet(), event_id="w")
    run_worker()
    job = q(db, "select attempts, done_at, last_error, not_before > now() as later from outbox")[0]
    assert job["attempts"] == 1 and job["done_at"] is None and job["later"] and "Too Many" in job["last_error"]


# ------------------------------------------------------------------ buttons
@pytest.fixture
def sent(client, db, device, tg):
    send(client, device, wallet(), event_id="w")
    run_worker()
    tg.calls.clear()
    return one_tx(db)


def test_accept_under_an_old_message_still_works(client, db, tg, sent):
    """Messages sent before D-032 still carry Accept; pressing it is answered and redraws the new buttons."""
    press(client, f"a:{sent['id']}", sent["tg_message_id"])
    assert one_tx(db)["confirmed_at"] is not None
    assert tg.of("answerCallbackQuery")[0]["text"] == "Принято"
    data = [b.get("callback_data") for row in tg.of("editMessageText")[0]["reply_markup"]["inline_keyboard"] for b in row]
    assert f"n:{sent['id']}" in data and f"a:{sent['id']}" not in data


def test_reject_deletes_the_row_but_not_the_raw_event(client, db, tg, sent):
    press(client, f"r:{sent['id']}", sent["tg_message_id"])
    assert q(db, "select count(*) as n from transactions")[0]["n"] == 0
    assert q(db, "select count(*) as n from raw_events")[0]["n"] == 1      # invariant 2
    assert "Отклонено" in tg.of("editMessageText")[0]["text"]
    assert tg.of("editMessageText")[0]["reply_markup"] == {"inline_keyboard": []}


def test_reject_from_a_merged_push_message_deletes_the_purchase(client, db, device, tg):
    send(client, device, push(), event_id="p")
    run_worker()
    push_id = one_tx(db)["id"]
    send(client, device, wallet(), event_id="w")          # the push becomes a duplicate of the Wallet row
    press(client, f"r:{push_id}", 1001)
    assert q(db, "select count(*) as n from transactions where status <> 'duplicate'")[0]["n"] == 0


def test_change_category_in_the_chat(client, db, tg, sent):
    press(client, f"c:{sent['id']}", sent["tg_message_id"])
    kb = tg.of("editMessageReplyMarkup")[0]["reply_markup"]["inline_keyboard"]
    cafe = next(b for row in kb for b in row if "Кафе" in b["text"])
    press(client, cafe["callback_data"], sent["tg_message_id"])
    t = q(db, "select t.category_manual, c.name from transactions t join categories c on c.id = t.category_id")[0]
    assert t["category_manual"] and t["name"] == "Кафе и рестораны"
    assert "Кафе и рестораны" in tg.of("editMessageText")[-1]["text"]


@pytest.mark.parametrize("user", [STRANGER, FRIEND])
def test_buttons_only_work_for_the_owner(client, db, tg, sent, user):
    press(client, f"r:{sent['id']}", sent["tg_message_id"], user=user)
    assert q(db, "select count(*) as n from transactions")[0]["n"] == 1
    assert tg.of("answerCallbackQuery")[0]["text"] in ("Нет доступа", "Операция не найдена — возможно, уже удалена")


def test_mini_app_edit_and_delete_update_the_message(client, db, tg, sent):
    client.patch(f"/api/transactions/{sent['id']}", json={"merchant": "Globus Plus"}, headers=auth())
    run_worker()
    assert "Globus Plus" in tg.of("editMessageText")[-1]["text"]
    client.delete(f"/api/transactions/{sent['id']}", headers=auth())
    run_worker()
    assert "Удалено" in tg.of("editMessageText")[-1]["text"]


# ------------------------------------------------------------------ webhook
def test_webhook_rejects_a_wrong_secret(client, db, tg, sent):
    r = client.post("/tg/webhook", json={"callback_query": {}}, headers={"X-Telegram-Bot-Api-Secret-Token": "nope"})
    assert r.status_code == 403
    assert client.post("/tg/webhook", json={}).status_code == 403
    assert tg.calls == []


def test_start(client, db, tg):
    hook(client, {"update_id": 1, "message": {"text": "/start", "from": {"id": OWNER}, "chat": {"id": OWNER}}})
    [m] = tg.of("sendMessage")
    assert m["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"] == "https://tracker.test/"
    tg.calls.clear()
    hook(client, {"update_id": 2, "message": {"text": "/start", "from": {"id": STRANGER}, "chat": {"id": STRANGER}}})
    [m] = tg.of("sendMessage")
    assert "Нет доступа" in m["text"] and str(STRANGER) in m["text"]


def test_webhook_survives_a_broken_update(client, db, tg):
    assert hook(client, {"update_id": 1, "callback_query": {"id": "x", "from": {"id": OWNER}, "data": "r:abc"}}).status_code == 200
    assert hook(client, {"update_id": 2, "message": {"text": "hi"}}).status_code == 200


# ------------------------------------------------------------------ expenses typed to the bot (R-031)
def say(client, text: str, user: int = OWNER, lang: str | None = None):
    sender = {"id": user, **({"language_code": lang} if lang else {})}
    return hook(client, {"update_id": 1, "message": {"text": text, "from": sender, "chat": {"id": user}}})


def test_typed_expense_is_saved_confirmed_with_a_message(client, db, tg):
    say(client, "350 кафе Sierra")
    t = one_tx(db)
    assert (t["source"], t["direction"], t["kind"], t["amount"], t["currency"], t["merchant"]) == \
        ("manual", "out", "purchase", Decimal("350.00"), "KGS", "Sierra")
    assert t["confirmed_at"] is not None and t["category_manual"] and t["edited"]
    assert q(db, "select code from categories where id = %s", t["category_id"])[0]["code"] == "cafes"
    [m] = tg.of("sendMessage")
    assert "−350 KGS" in m["text"] and "Sierra" in m["text"]
    data = [b.get("callback_data") for row in m["reply_markup"]["inline_keyboard"] for b in row]
    assert f"r:{t['id']}" in data and f"n:{t['id']}" in data
    assert (t["tg_chat_id"], t["tg_message_id"]) == (OWNER, 1001)
    assert q(db, "select count(*) as n from raw_events")[0]["n"] == 0
    assert q(db, "select count(*) as n from outbox")[0]["n"] == 0


def test_typed_expense_date_currency_and_income(client, db, tg):
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    say(client, "$20 Spotify вчера")
    say(client, "+50000 зарплата")
    rows = q(db, "select * from transactions order by id")
    assert (rows[0]["currency"], rows[0]["merchant"]) == ("USD", "Spotify")
    yesterday = datetime.now(ZoneInfo("Asia/Bishkek")).date() - timedelta(days=1)
    assert rows[0]["occurred_at"].astimezone(ZoneInfo("Asia/Bishkek")).date() == yesterday
    assert (rows[1]["direction"], rows[1]["kind"], rows[1]["category_id"]) == ("in", "topup", None)


def test_typed_expense_uses_merchant_rules(client, db, tg):
    from app.db import pool
    from app.services import apply_merchant_rule
    with pool.connection() as c:
        u = c.execute("insert into users (telegram_user_id) values (%s) returning id", (OWNER,)).fetchone()
        cat = c.execute("select id from categories where code = 'groceries'").fetchone()["id"]
        apply_merchant_rule(c, u["id"], "globus", cat)
        c.commit()
    say(client, "450 Globus")
    t = one_tx(db)
    assert (t["category_id"], t["category_manual"], t["merchant"]) == (cat, False, "Globus")


def test_typed_expense_buttons_work(client, db, tg):
    say(client, "350 такси")
    t = one_tx(db)
    press(client, f"r:{t['id']}", t["tg_message_id"])
    assert q(db, "select count(*) as n from transactions")[0]["n"] == 0


def test_text_without_an_amount_gets_the_help(client, db, tg):
    say(client, "привет", lang="en")
    [m] = tg.of("sendMessage")
    assert "<code>350 cafe</code>" in m["text"] and m["parse_mode"] == "HTML"
    assert q(db, "select count(*) as n from transactions")[0]["n"] == 0
    tg.calls.clear()
    say(client, "/help")                                  # the first message saved the user's language (D-025)
    [m] = tg.of("sendMessage")
    assert "<code>350 cafe</code>" in m["text"]
    tg.calls.clear()
    say(client, "/help", user=FRIEND)
    assert "<code>350 кафе</code>" in tg.of("sendMessage")[0]["text"]


def test_typed_expense_from_a_stranger_is_refused(client, db, tg):
    say(client, "350 кафе", user=STRANGER)
    [m] = tg.of("sendMessage")
    assert "Нет доступа" in m["text"]
    assert q(db, "select count(*) as n from transactions")[0]["n"] == 0
    assert q(db, "select count(*) as n from users")[0]["n"] == 0


def test_typed_expense_in_english_matches_english_names(client, db, tg):
    say(client, "350 cafe", lang="en")
    t = one_tx(db)
    assert q(db, "select code from categories where id = %s", t["category_id"])[0]["code"] == "cafes"
    assert "Cafés and restaurants" in tg.of("sendMessage")[0]["text"]


def test_button_is_answered_before_the_message_is_redrawn(client, db, tg, sent):
    t = one_tx(db)
    press(client, f"u:{t['id']}", t["tg_message_id"])
    methods = [m for m, _ in tg.calls]
    assert methods.index("answerCallbackQuery") < methods.index("editMessageText")


# ------------------------------------------------------------------ notes from the chat (R-034, D-032)
def reply(client, text: str, to: int, user: int = OWNER, message_id: int = 5000):
    return hook(client, {"update_id": 1, "message": {"message_id": message_id, "text": text, "from": {"id": user},
                                                     "chat": {"id": user}, "reply_to_message": {"message_id": to}}})


def test_note_button_asks_for_a_reply(client, db, tg, sent):
    press(client, f"n:{sent['id']}", sent["tg_message_id"])
    [m] = tg.of("sendMessage")
    assert m["reply_markup"]["force_reply"] is True
    assert m["reply_parameters"]["message_id"] == sent["tg_message_id"]
    assert q(db, "select transaction_id, message_id from note_prompts") ==         [{"transaction_id": sent["id"], "message_id": 1002}]
    assert tg.of("editMessageText") == []                     # the operation message stays as it is


def test_reply_to_the_prompt_saves_the_note_and_cleans_the_chat(client, db, tg, sent):
    press(client, f"n:{sent['id']}", sent["tg_message_id"])
    tg.calls.clear()
    reply(client, "  подарок <коллеге>  ", to=1002)
    t = one_tx(db)
    assert t["note"] == "подарок <коллеге>" and not t["edited"]
    assert sorted(d["message_id"] for d in tg.of("deleteMessage")) == [1002, 5000]   # the prompt and the reply
    [e] = tg.of("editMessageText")
    assert e["message_id"] == sent["tg_message_id"] and "📝 подарок &lt;коллеге&gt;" in e["text"]
    assert q(db, "select count(*) as n from note_prompts")[0]["n"] == 0
    assert tg.of("sendMessage") == []                         # not taken for a typed expense


def test_reply_to_the_operation_message_is_a_note_too(client, db, tg, sent):
    reply(client, "на двоих", to=sent["tg_message_id"])
    assert one_tx(db)["note"] == "на двоих"
    assert [d["message_id"] for d in tg.of("deleteMessage")] == [5000]


def test_dash_clears_the_note(client, db, tg, sent):
    reply(client, "на двоих", to=sent["tg_message_id"])
    reply(client, "-", to=sent["tg_message_id"])
    assert one_tx(db)["note"] is None
    assert "📝" not in tg.of("editMessageText")[-1]["text"]


def test_a_second_note_button_closes_the_first_prompt(client, db, tg, sent):
    press(client, f"n:{sent['id']}", sent["tg_message_id"])
    press(client, f"n:{sent['id']}", sent["tg_message_id"])
    assert [d["message_id"] for d in tg.of("deleteMessage")] == [1002]
    assert [r["message_id"] for r in q(db, "select message_id from note_prompts")] == [1003]


def test_a_long_note_is_cut(client, db, tg, sent):
    reply(client, "я" * 600, to=sent["tg_message_id"])
    assert len(one_tx(db)["note"]) == 500


def test_reply_to_another_message_is_a_typed_expense(client, db, tg, sent):
    reply(client, "350 кафе", to=999)
    assert q(db, "select count(*) as n from transactions where source = 'manual'")[0]["n"] == 1


def test_a_stranger_cannot_write_a_note(client, db, tg, sent):
    reply(client, "чужая", to=sent["tg_message_id"], user=STRANGER)
    assert one_tx(db)["note"] is None


def test_note_on_a_deleted_operation_is_not_saved(client, db, tg, sent):
    press(client, f"n:{sent['id']}", sent["tg_message_id"])
    press(client, f"r:{sent['id']}", sent["tg_message_id"])
    assert q(db, "select count(*) as n from note_prompts")[0]["n"] == 0     # gone with the row
    tg.calls.clear()
    reply(client, "поздно", to=1002)
    assert tg.of("deleteMessage") == []
