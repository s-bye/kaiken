"""Push and Wallet parsing on fixtures made from real bank texts (R-003), anonymized: the format is kept,
people's names, accounts and balances are made up. No database."""
from decimal import Decimal

import pytest

from app.parser import PARSER_VERSION, normalize, parse_push, parse_wallet

LRM, LOW = "‎", "̲"          # Simbank puts a bidi mark before every line and writes the som as "c̲"


def simbank(title: str, body: str) -> dict:
    return {"title": f"{LRM}{title}", "subtitle": "", "body": LRM + body.replace("c", "c" + LOW), "app": "Simbank"}


def som(s: str) -> str:
    return s.replace("c", "c" + LOW)


PUSHES = [
    # (push, status, direction, kind, amount, merchant, balance)
    (simbank(som("💸 17 c"), "Тулпар\nБаланс 2 745,68 c"),
     "parsed", "out", "purchase", "17.00", "Тулпар", "2745.68"),
    (simbank(som("🍞 117 c"), "VTS SHOP KG\nБаланс 2 628,68 c  🎁 Кешбэк 2.34 c"),     # cashback is not income
     "parsed", "out", "purchase", "117.00", "VTS SHOP KG", "2628.68"),
    (simbank(som("🍽 1 050 c"), "VTS IP IVANOVA ANNA\nБаланс 1 561,68 c  🎁 Кешбэк 31.50 c"),
     "parsed", "out", "purchase", "1050.00", "VTS IP IVANOVA ANNA", "1561.68"),
    (simbank(som("🍞 250,88 c"), "Азия\nБаланс 1 310,80 c  🎁 Кешбэк 5.02 c"),
     "parsed", "out", "purchase", "250.88", "Азия", "1310.80"),
    (simbank(som("🤑 470 c"), "Петрова А.Б.\nELQR\nБаланс 1 780,80 c"),
     "parsed", "in", "transfer", "470.00", "Петрова А.Б", "1780.80"),
    (simbank(som("🤑 5 500 c"), "KICB\nБаланс 7 263,80 c"),                          # the sender's bank, not ours
     "parsed", "in", "transfer", "5500.00", "KICB", "7263.80"),
    (simbank(som("💸 5 250 c"), "АЙБЕК Т.\nБаланс 2 013,80 c"),                       # to a person
     "parsed", "out", "transfer", "5250.00", "АЙБЕК Т", "2013.80"),
    ({"title": "", "subtitle": "", "app": "MBANK",
      "body": "Перевод: 26 KGS\nИван П.\nСчёт: *1234\nДоступно: 678,57 KGS"},
     "parsed", "out", "transfer", "26.00", "Иван П", "678.57"),
    ({"title": "", "subtitle": "", "app": "MBANK",
      "body": "Покупка: 70 KGS\nОплата по QR\nСчёт: *1234\nДоступно: 608,57 KGS"},
     "parsed", "out", "purchase", "70.00", "Оплата по QR", "608.57"),
    ({"title": "O!Bank", "subtitle": "", "app": "Мой О! + Банк",
      "body": "Входящий платеж на 5250.00 KGS от Сидоров Б. В."},
     "parsed", "in", "transfer", "5250.00", "Сидоров Б. В", None),
    ({"title": "O!Bank", "subtitle": "", "app": "Мой О! + Банк", "body": "Заработная плата: 29200.00 KGS"},
     "parsed", "in", "other", "29200.00", None, None),
    ({"title": "5250.00 сом оплачено", "subtitle": "", "app": "Мой О! + Банк", "body": "Сервис: O!Travel"},
     "parsed", "out", "purchase", "5250.00", "O!Travel", None),
    ({"title": "2000.00 сом оплачено", "subtitle": "", "app": "Мой О! + Банк", "body": "Сервис: Иван П."},   # to a person
     "parsed", "out", "transfer", "2000.00", "Иван П", None),
    ({"title": "MBANK", "subtitle": "", "app": "MBANK",                                       # the same, under a title
      "body": "Покупка: 246,07 KGS\nМой дом\nСчёт: *1234\nДоступно: 15,5 KGS"},
     "parsed", "out", "purchase", "246.07", "Мой дом", "15.50"),
    ({"title": "", "subtitle": "", "app": "MBANK",                                            # purchases come with \r\n
      "body": "Покупка: 84,46 KGS\r\nМой дом\r\nСчёт: *1234\r\nДоступно: 31,04 KGS"},
     "parsed", "out", "purchase", "84.46", "Мой дом", "31.04"),
    ({"title": "", "subtitle": "", "app": "MBANK",                                            # the sender, not "Cash-in"
      "body": "Пополнение: 100 KGS\nCash-in\nОтправитель: ИВАНОВ И. П.\nСчёт: *1234\n"},
     "parsed", "in", "topup", "100.00", "ИВАНОВ И. П", None),
    # no amount: ads and notices are ignored, not sent to the inbox
    ({"title": "Баланс пополнится сам🤩", "subtitle": "", "app": "Мой О! + Банк",
      "body": "Подключите «Умный автоплатёж» – он пополнит баланс вовремя и на нужную сумму"},
     "ignored", None, None, None, None, None),
    ({"title": "🛒 Кешбэк до 7% с «Бирге+»", "subtitle": "", "app": "Мой О! + Банк",
      "body": "Откройте карту «Бирге+» и оплачивайте покупки по QR"},
     "ignored", None, None, None, None, None),
    ({"title": "Билет оплачен", "subtitle": "", "app": "Мой О! + Банк", "body": "Желаем приятного полёта"},
     "ignored", None, None, None, None, None),
]


@pytest.mark.parametrize("p, status, direction, kind, amount, merchant, balance", PUSHES)
def test_push(p, status, direction, kind, amount, merchant, balance):
    r = parse_push(p)
    got = (r.status, r.direction, r.kind, r.amount, r.merchant, r.balance)
    dec = lambda v: Decimal(v) if v else None
    assert got == (status, direction, kind, dec(amount), merchant, dec(balance))
    if r.amount is not None:
        assert r.currency == "KGS" and isinstance(r.amount, Decimal)                # invariant 5


@pytest.mark.parametrize("app, bank", [("Simbank", "Simbank"), ("MBANK", "MBANK"), ("Мой О! + Банк", "O!Bank"),
                                       ("BTB", "BTB"), ("Бай-Түшүм", "BTB"), ("Optima24", "Optima"),
                                       ("Some New Bank", "Some New Bank")])
def test_bank_comes_from_the_app_name(app, bank):
    assert parse_push({"title": "", "body": "Покупка 100 KGS", "app": app}).bank == bank


def test_app_name_wins_over_a_bank_named_in_the_body():
    assert parse_push(simbank(som("🤑 5 500 c"), "KICB\nБаланс 7 263,80 c")).bank == "Simbank"


def test_simbank_template_needs_simbank():
    """The emoji template is not applied to another bank's push."""
    r = parse_push({"title": "🍞 117 c", "body": "Магазин", "app": "MBANK"})
    assert r.kind is None or r.merchant != "Магазин"


def test_normalize_drops_invisible_marks():
    assert normalize(f"{LRM}💸 17 c{LOW}") == "💸 17 c"


def test_wallet_matches_the_simbank_push():
    """Apple Pay and the Simbank push of one purchase give the same amount and currency, so they merge (D-005)."""
    w = parse_wallet({"amount": "KGS 17,00", "merchant": "Tulpar-Card", "card": "Simbank Visa Black", "name": "x"})
    p = parse_push(PUSHES[0][0])
    assert (w.direction, w.amount, w.currency, w.bank) == (p.direction, p.amount, p.currency, p.bank)


def test_parser_version():
    assert PARSER_VERSION == 3


@pytest.mark.parametrize("title, body, notice", [
    ("Билет оплачен", "Желаем приятного полёта", "Билет оплачен"),
    ("", "Заказ доставлен", "Заказ доставлен"),
    ("🛒 Кешбэк до 7% с «Бирге+»", "Откройте карту «Бирге+»", None),                   # an ad
    ("Баланс пополнится сам🤩", "Подключите «Умный автоплатёж»", None),
    ("O!Bank", "Ваш код 1234, никому не сообщайте", None),
])
def test_a_push_without_an_amount_may_be_a_notice(title, body, notice):
    """A notice is joined to the payment next to it (D-028); ads and codes are not."""
    r = parse_push({"title": title, "subtitle": "", "body": body, "app": "Мой О! + Банк"})
    assert r.status == "ignored" and r.debug.get("notice") == notice
