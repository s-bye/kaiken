"""Bot message rendering and classification (D-022), no DB."""
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from app import notify


def tx(**kw):
    base = {"id": 7, "status": "parsed", "direction": "out", "kind": "purchase", "amount": Decimal("450.00"),
            "currency": "KGS", "merchant": "Globus", "bank": "MBANK", "card": "*1234", "category": "Продукты",
            "category_emoji": "🛒", "occurred_at": datetime(2026, 11, 23, 4, 5, tzinfo=timezone.utc),
            "confirmed_at": None}
    return {**base, **kw}


@pytest.mark.parametrize("kw, kind", [
    ({}, "expense"),
    ({"direction": "in", "kind": "refund"}, "income"),
    ({"direction": "in", "kind": "transfer"}, "transfer"),
    ({"direction": "out", "kind": "transfer"}, "transfer"),
    ({"kind": "withdrawal"}, "withdrawal"),
    ({"status": "unparsed", "direction": None, "kind": None}, "unparsed"),
    ({"status": "duplicate"}, None),
    ({"status": "ignored"}, None),
])
def test_classify(kw, kind):
    assert notify.classify(tx(**kw)) == kind


def test_render_expense_in_local_time():
    text = notify.render(tx())
    assert "<b>−450 KGS</b>" in text and "Globus" in text and "🛒 Продукты · MBANK · *1234" in text
    assert "23.11 10:05" in text   # UTC 04:05 → Asia/Bishkek


def test_render_escapes_values_from_notifications():
    text = notify.render(tx(merchant="<b>Evil</b> & Co"))
    assert "&lt;b&gt;Evil&lt;/b&gt; &amp; Co" in text and "<b>Evil" not in text


def test_render_unparsed_shows_the_raw_text_escaped():
    text = notify.render(tx(status="unparsed", direction=None, kind=None, amount=None,
                            raw_title="Банк", raw_text="Что-то <странное>"))
    assert "Не удалось разобрать" in text and "Что-то &lt;странное&gt;" in text


def test_fmt_amount():
    assert notify.fmt_amount(Decimal("1234567.5"), "KGS", "in") == "+1 234 567,50 KGS"


def test_keyboard_has_a_note_and_no_accept():
    kb = notify.main_keyboard(tx())["inline_keyboard"]
    assert [b.get("callback_data") for b in kb[0]] == ["n:7", "r:7"]
    data = [b.get("callback_data") for row in kb for b in row]
    assert "c:7" in data and "a:7" not in data
    edit = [b for row in kb for b in row if "web_app" in b]
    assert edit[0]["web_app"]["url"] == "https://tracker.test/?tx=7"
    own = [b.get("callback_data") for row in notify.main_keyboard(tx(pair_id=8))["inline_keyboard"] for b in row]
    assert own[:3] == ["n:7", "r:7", "u:7"]
    unparsed = notify.main_keyboard(tx(status="unparsed", direction=None, kind=None))["inline_keyboard"]
    assert [b.get("callback_data") for row in unparsed for b in row] == [None, "r:7"]


def test_render_shows_the_note_and_no_accepted_line():
    text = notify.render(tx(note="на <двоих>", confirmed_at=datetime.now(timezone.utc)))
    assert "📝 на &lt;двоих&gt;" in text and "✅" not in text
    assert "📝 на двоих" in notify.render(tx(pair_id=8, kind="transfer", note="на двоих"))


def test_short_detail_hides_amounts(monkeypatch):
    from app import config
    monkeypatch.setattr(config.settings.telegram, "notify_detail", "short")
    text = notify.render(tx())
    assert "450" not in text and "Globus" not in text
    text = notify.render(tx(note="секрет"))
    assert "секрет" not in text and "📝 Есть заметка" in text


def test_wanted_falls_back_to_the_config_default():
    assert notify.wanted(None) == {"expense", "unparsed"}
    assert notify.wanted([]) == set()
    assert notify.wanted(["income"]) == {"income"}
