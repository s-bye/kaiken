"""Languages (D-024, D-025): dictionaries, server-side words, the user's language."""
import json
import re
from decimal import Decimal

import pytest

from app import i18n, notify
from conftest import OWNER, STRANGER, WEBHOOK_SECRET, auth, push, q, run_worker, send, wallet


def words(code: str) -> dict:
    return json.loads((i18n.DIR / f"{code}.json").read_text(encoding="utf-8"))


def test_every_language_has_every_key_and_placeholder():
    """A new language file must cover the default one, with the same {placeholders} and plural forms."""
    base = words(i18n.default())
    for code in i18n.codes():
        d = words(code)
        assert set(d) == set(base), f"{code}: missing {sorted(set(base) - set(d))}, extra {sorted(set(d) - set(base))}"
        for key, v in base.items():
            forms = list(v.values()) if isinstance(v, dict) else [v]
            theirs = list(d[key].values()) if isinstance(d[key], dict) else [d[key]]
            assert isinstance(d[key], dict) == isinstance(v, dict), f"{code}.{key}: plural form mismatch"
            if isinstance(v, dict):
                assert "other" in d[key], f"{code}.{key}: no 'other' plural form"
            want = {p for f in forms for p in re.findall(r"\{(\w+)\}", f)}
            got = {p for f in theirs for p in re.findall(r"\{(\w+)\}", f)}
            assert got == want, f"{code}.{key}: placeholders {got} != {want}"


def test_every_word_the_mini_app_asks_for_exists():
    """t("key") with a missing key would show the key itself on the screen (R-035)."""
    static = i18n.DIR.parent
    code = "\n".join(p.read_text(encoding="utf-8") for p in [static / "index.html", *(static / "js").glob("*.js")])
    code = re.sub(r"^\s*//.*$", "", code, flags=re.M)   # comments show examples
    used = set(re.findall(r'\bt\("([\w.]+)"', code)) | set(re.findall(r'data-i18n(?:-aria)?="([\w.]+)"', code))
    assert len(used) > 50 and used <= set(words(i18n.default())), sorted(used - set(words(i18n.default())))


@pytest.mark.parametrize("code, word", [("ru", "принять"), ("en", "accept it"), ("en", "can accept")])
def test_no_text_offers_accept(code, word):
    """The Accept button is gone (D-032)."""
    texts = [f for v in words(code).values() for f in (v.values() if isinstance(v, dict) else [v])]
    assert not [x for x in texts if word in x]


def test_index_lists_files_that_exist():
    for code in i18n.codes():
        assert (i18n.DIR / f"{code}.json").is_file()
    assert i18n.default() in i18n.codes()


@pytest.mark.parametrize("candidates, lang", [
    (("en",), "en"), (("en-GB",), "en"), (("EN",), "en"), (("de",), "ru"), ((None, "en"), "en"), ((None, None), "ru"),
])
def test_pick(candidates, lang):
    assert i18n.pick(*candidates) == lang


def test_server_words_and_fallback():
    assert i18n.t("en", "bot.categorySet", name="Food") == "Category: Food"
    assert i18n.t("de", "bot.accepted") == "Принято"           # unknown language → the default
    assert i18n.t("en", "no.such.key") == "no.such.key"


def test_amounts_follow_the_language():
    assert notify.fmt_amount(Decimal("1234567.5"), "KGS", "in", "en") == "+1,234,567.50 KGS"
    assert notify.fmt_amount(Decimal("1234567.5"), "KGS", "in", "ru") == "+1 234 567,50 KGS"


# ------------------------------------------------------------------ with the database
@pytest.mark.db
def test_first_login_takes_telegrams_language(client, db):
    assert client.get("/api/me", headers=auth(lang="en")).json()["lang"] == "en"
    # later Telegram language changes don't override the stored choice
    assert client.get("/api/me", headers=auth(lang="ru")).json()["lang"] == "en"


@pytest.mark.db
def test_unsupported_telegram_language_gets_the_default(client, db):
    assert client.get("/api/me", headers=auth(lang="de")).json()["lang"] == "ru"


@pytest.mark.db
def test_change_language(client, db):
    assert client.put("/api/settings/lang", json={"lang": "en"}, headers=auth()).json() == {"ok": True, "lang": "en"}
    assert client.get("/api/me", headers=auth()).json()["lang"] == "en"
    assert client.put("/api/settings/lang", json={"lang": "xx"}, headers=auth()).status_code == 422
    assert q(db, "select lang from users")[0]["lang"] == "en"


@pytest.mark.db
def test_bot_writes_in_the_users_language(client, db, device, tg):
    client.put("/api/settings/lang", json={"lang": "en"}, headers=auth())
    send(client, device, wallet(), event_id="w")
    run_worker()
    [m] = tg.of("sendMessage")
    labels = [b["text"] for row in m["reply_markup"]["inline_keyboard"] for b in row]
    assert "−450 KGS" in m["text"] and "📝 Note" in labels and "❌ Reject" in labels
    tx = q(db, "select id, tg_message_id from transactions")[0]
    client.post("/tg/webhook", headers={"X-Telegram-Bot-Api-Secret-Token": WEBHOOK_SECRET}, json={
        "update_id": 1, "callback_query": {"id": "cq", "from": {"id": OWNER}, "data": f"n:{tx['id']}",
                                           "message": {"message_id": tx["tg_message_id"], "chat": {"id": OWNER}}}})
    prompt = tg.of("sendMessage")[-1]
    assert prompt["text"].startswith("📝 Reply to this message") and prompt["reply_markup"]["input_field_placeholder"] == "Note"


@pytest.mark.db
def test_start_for_a_stranger_uses_their_telegram_language(client, db, tg):
    client.post("/tg/webhook", headers={"X-Telegram-Bot-Api-Secret-Token": WEBHOOK_SECRET}, json={
        "update_id": 1, "message": {"text": "/start", "from": {"id": STRANGER, "language_code": "en"}, "chat": {"id": STRANGER}}})
    [m] = tg.of("sendMessage")
    assert m["text"].startswith("No access") and str(STRANGER) in m["text"]


# ------------------------------------------------------------------ default categories (D-026)
@pytest.mark.db
def test_every_default_category_has_a_code_with_words(client, db):
    rows = q(db, "select name, code from categories where user_id is null")
    assert len(rows) == 16 and all(r["code"] for r in rows)
    for code in i18n.codes():
        d = words(code)
        missing = [r["code"] for r in rows if f"category.{r['code']}" not in d]
        assert not missing, f"{code}: no words for {missing}"
    # Russian words match the seeded names, so nothing changes for Russian users
    assert all(i18n.category_name("ru", r["code"], None) == r["name"] for r in rows)


@pytest.mark.db
def test_categories_api_returns_codes(client, db):
    cats = client.get("/api/categories", headers=auth()).json()
    assert {"groceries", "cafes", "other"} <= {c["code"] for c in cats}
    own = client.post("/api/categories", json={"name": "Собака", "emoji": "🐕"}, headers=auth()).json()
    assert next(c for c in client.get("/api/categories", headers=auth()).json() if c["id"] == own["id"])["code"] is None


@pytest.mark.db
def test_bot_categories_in_english(client, db, device, tg):
    client.put("/api/settings/lang", json={"lang": "en"}, headers=auth())
    send(client, device, wallet(), event_id="w")
    run_worker()
    tx = q(db, "select id, tg_message_id from transactions")[0]
    hook = lambda data: client.post("/tg/webhook", headers={"X-Telegram-Bot-Api-Secret-Token": WEBHOOK_SECRET}, json={
        "update_id": 1, "callback_query": {"id": "cq", "from": {"id": OWNER}, "data": data,
                                           "message": {"message_id": tx["tg_message_id"], "chat": {"id": OWNER}}}})
    hook(f"c:{tx['id']}")
    labels = [b["text"] for row in tg.of("editMessageReplyMarkup")[0]["reply_markup"]["inline_keyboard"] for b in row]
    assert "🍽 Cafés and restaurants" in labels and not any("Кафе" in x for x in labels) and "← Back" in labels
    cafes = q(db, "select id from categories where code = 'cafes'")[0]["id"]
    hook(f"s:{tx['id']}:{cafes}")
    assert tg.of("answerCallbackQuery")[-1]["text"] == "Category: Cafés and restaurants"
    assert "Cafés and restaurants" in tg.of("editMessageText")[-1]["text"]


@pytest.mark.db
def test_transfers_get_their_category_by_code(client, db, device):
    send(client, device, push("Перевод 500,00 KGS Азамат К. Карта *1234"), event_id="t")
    row = q(db, "select c.code from transactions t join categories c on c.id = t.category_id")
    assert row and row[0]["code"] == "transfers"


@pytest.mark.db
def test_csv_in_english(client, db, device):
    client.put("/api/settings/lang", json={"lang": "en"}, headers=auth())
    send(client, device, wallet(), event_id="w")
    link = client.get("/api/export-link?month=2026-11", headers=auth()).json()
    text = client.get(link["url"].replace("https://tracker.test", "")).text
    assert text.lstrip("﻿").startswith("date;bank;card") and "Groceries" in text
