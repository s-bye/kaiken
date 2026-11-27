"""Expenses typed to the bot as one line (R-031): `350 кафе`, `1 200 такси вчера`, `$20 Spotify`, `+50000 зарплата`.

`parse_entry` is pure: amount, currency, direction, date and the free text. `match_category` finds a category whose
name (in any UI language) shares a word with the text. The bot (`bot.handle_entry`) writes the row.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

MAX_AMOUNT = Decimal("999999999999.99")   # numeric(14,2), invariant 5

# words and symbols → ISO code; the symbols may stick to the number ($20, 20$, 350с)
CURRENCY = {
    "с": "KGS", "сом": "KGS", "сома": "KGS", "сомов": "KGS", "kgs": "KGS", "som": "KGS",
    "$": "USD", "usd": "USD", "долл": "USD", "доллар": "USD", "доллара": "USD", "долларов": "USD",
    "₽": "RUB", "rub": "RUB", "руб": "RUB", "рубль": "RUB", "рубля": "RUB", "рублей": "RUB",
    "€": "EUR", "eur": "EUR", "евро": "EUR",
    "₸": "KZT", "kzt": "KZT", "тенге": "KZT",
}
DAYS_AGO = {"сегодня": 0, "today": 0, "вчера": 1, "yesterday": 1, "позавчера": 2}

SIGN = r"(?P<sign>[+\-−])?"
SYMBOL = r"(?P<pre>[$€₽₸])?"
NUMBER = r"(?P<int>\d{1,3}(?:[   ]\d{3})+(?!\d)|\d+)(?:[.,](?P<frac>\d{1,2}))?(?!\d)"
THOUSANDS = r"(?:\s?(?P<k>к|k|тыс\.?)(?=\s|$))?"
HEAD = re.compile(rf"^\s*{SIGN}\s*{SYMBOL}\s*{NUMBER}{THOUSANDS}", re.I)
CURRENCY_AFTER = re.compile(r"^\s*(?P<cur>[$€₽₸]|[^\W\d_]+\.?)(?=\s|$)", re.I)
DATE = re.compile(r"^(?P<d>\d{1,2})\.(?P<m>\d{1,2})(?:\.(?P<y>\d{2}|\d{4}))?$")


@dataclass
class Entry:
    amount: Decimal
    currency: str
    direction: str          # "out" or "in"
    day: date | None        # None: now
    text: str               # what is left: merchant and/or category words


def parse_day(word: str, today: date) -> date | None:
    w = word.lower()
    if w in DAYS_AGO:
        return today - timedelta(days=DAYS_AGO[w])
    m = DATE.match(w)
    if not m:
        return None
    y = int(m["y"]) if m["y"] else today.year
    y = y + 2000 if y < 100 else y
    try:
        d = date(y, int(m["m"]), int(m["d"]))
    except ValueError:
        return None
    return d.replace(year=d.year - 1) if not m["y"] and d > today else d


def parse_entry(text: str, today: date, default_currency: str = "KGS") -> Entry | None:
    """One line → Entry, or None when it does not start with an amount."""
    m = HEAD.match(text or "")
    if not m:
        return None
    digits = re.sub(r"\D", "", m["int"]) + "." + (m["frac"] or "0")
    try:
        amount = Decimal(digits) * (1000 if m["k"] else 1)
    except InvalidOperation:
        return None
    if amount <= 0 or amount > MAX_AMOUNT:
        return None
    currency = CURRENCY.get(m["pre"] or "")
    rest = text[m.end():]
    if not currency and (c := CURRENCY_AFTER.match(rest)) and c["cur"].lower().rstrip(".") in CURRENCY:
        currency = CURRENCY[c["cur"].lower().rstrip(".")]
        rest = rest[c.end():]
    words = rest.split()
    day = None
    for i in (-1, 0):   # the date goes last or first: `1200 такси вчера`, `1200 вчера такси`
        if words and (d := parse_day(words[i], today)):
            day = d
            words.pop(i)
            break
    return Entry(amount=amount.quantize(Decimal("0.01")), currency=currency or default_currency,
                 direction="in" if m["sign"] == "+" else "out", day=day, text=" ".join(words))


def fold(s: str) -> str:
    """Lower case without accents, on both sides of a comparison: `Cafés` ~ `cafe`, `ёлка` ~ `елка`."""
    return "".join(ch for ch in unicodedata.normalize("NFKD", (s or "").lower()) if not unicodedata.combining(ch))


def words_of(s: str) -> list[str]:
    """Words of 4+ letters: `и`, `and`, `для` never match a category."""
    return [w for w in re.findall(r"[^\W_]+", fold(s)) if len(w) >= 4]


def same_word(a: str, b: str) -> bool:
    """`кафе` ~ `кафе`, `транс` ~ `транспорт`, `аптека` ~ `аптеки`: one is a prefix of the other (both have 4+
    letters, `words_of`), or they share a 5-letter stem."""
    short, long_ = sorted((a, b), key=len)
    return long_.startswith(short) or len(short) >= 5 and a[:5] == b[:5]


def match_category(text: str, categories: list[tuple[int, list[str]]]) -> tuple[int, str] | None:
    """`categories`: (id, its names in every language), in display order. Returns (id, the word that matched)."""
    for word in words_of(text):
        for cat_id, names in categories:
            if any(same_word(word, n) for name in names for n in words_of(name)):
                return cat_id, word
    return None


def strip_word(text: str, word: str) -> str:
    """The text without the matched category word, e.g. `кафе Sierra` → `Sierra`."""
    kept, dropped = [], False
    for w in text.split():
        if not dropped and fold(w).strip(".,;:!?") == word:
            dropped = True
            continue
        kept.append(w)
    return " ".join(kept)
