"""Expenses typed to the bot (R-031): the one-line parser and category matching. No database."""
from datetime import date
from decimal import Decimal

import pytest

from app.bot.manual import match_category, parse_entry, strip_word

TODAY = date(2026, 11, 23)


@pytest.mark.parametrize("text, amount, currency, direction, day, rest", [
    ("350 кафе", "350.00", "KGS", "out", None, "кафе"),
    ("1 200 такси вчера", "1200.00", "KGS", "out", date(2026, 11, 22), "такси"),
    ("1 200 такси", "1200.00", "KGS", "out", None, "такси"),             # NBSP as the group separator
    ("1200 вчера такси", "1200.00", "KGS", "out", date(2026, 11, 22), "такси"),
    ("350,50 сом", "350.50", "KGS", "out", None, ""),
    ("350.5 Globus", "350.50", "KGS", "out", None, "Globus"),
    ("350с продукты Globus", "350.00", "KGS", "out", None, "продукты Globus"),
    ("$20 Spotify", "20.00", "USD", "out", None, "Spotify"),
    ("20$ Spotify", "20.00", "USD", "out", None, "Spotify"),
    ("15 € Booking", "15.00", "EUR", "out", None, "Booking"),
    ("500 руб. Ozon", "500.00", "RUB", "out", None, "Ozon"),
    ("+50000 зарплата", "50000.00", "KGS", "in", None, "зарплата"),
    ("−300 такси", "300.00", "KGS", "out", None, "такси"),
    ("1.5к Globus 21.11", "1500.00", "KGS", "out", date(2026, 11, 21), "Globus"),
    ("350 кафе 31.12", "350.00", "KGS", "out", date(2025, 12, 31), "кафе"),   # no year and in the future: last year
    ("350 кафе 01.02.2026", "350.00", "KGS", "out", date(2026, 2, 1), "кафе"),
    ("350 кафе позавчера", "350.00", "KGS", "out", date(2026, 11, 21), "кафе"),
    ("350 cafe yesterday", "350.00", "KGS", "out", date(2026, 11, 22), "cafe"),
    ("2 500", "2500.00", "KGS", "out", None, ""),
])
def test_parse_entry(text, amount, currency, direction, day, rest):
    e = parse_entry(text, TODAY)
    assert e is not None
    assert (e.amount, e.currency, e.direction, e.day, e.text) == (Decimal(amount), currency, direction, day, rest)
    assert isinstance(e.amount, Decimal)                                       # invariant 5


@pytest.mark.parametrize("text", ["кафе 350", "", "привет", "0 кафе", "+0", "9999999999999 кафе", "/start"])
def test_not_an_entry(text):
    assert parse_entry(text, TODAY) is None


def test_a_bad_date_stays_in_the_text():
    assert parse_entry("350 кафе 31.02", TODAY).text == "кафе 31.02"


CATS = [(1, ["Продукты", "Groceries"]), (2, ["Кафе и рестораны", "Cafés and restaurants"]),
        (3, ["Транспорт и такси", "Transport and taxis"]), (4, ["Здоровье и аптеки", "Health and pharmacies"])]


@pytest.mark.parametrize("text, cat, rest", [
    ("кафе", 2, ""),
    ("кафе Sierra", 2, "Sierra"),
    ("cafe Sierra", 2, "Sierra"),           # accents are ignored: Cafés
    ("Такси", 3, ""),
    ("taxi", 3, ""),
    ("аптека Неман", 4, "Неман"),            # the same stem: аптека ~ аптеки
    ("продукты Globus", 1, "Globus"),
])
def test_match_category(text, cat, rest):
    hit = match_category(text, CATS)
    assert hit and hit[0] == cat
    assert strip_word(text, hit[1]) == rest


@pytest.mark.parametrize("text", ["Globus", "bread and milk", "и", "кофе"])
def test_no_category(text):
    assert match_category(text, CATS) is None
