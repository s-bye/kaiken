"""Parser for bank push notifications and Apple Wallet transactions.

Pure functions, no DB: an event payload in, a ParseResult out.
The bank is detected from the text — the event carries no source app id (D-006).
KG bank push formats are undocumented, so the rules are heuristic;
raw events live in raw_events and can be reparsed after the rules change (D-002).
Russian/Kyrgyz keywords below are data: they match the banks' notification texts.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict
from decimal import Decimal, InvalidOperation

PARSER_VERSION = 3   # 3: MBANK under a title, O!Bank transfers to a person; 2: Simbank, MBANK and O!Bank formats, the app name, a push without an amount is ignored

# ---------------------------------------------------------------- banks
# order matters: more specific first
BANKS: list[tuple[str, tuple[str, ...]]] = [
    ("MBANK",     ("mbank", "мбанк", "m bank")),
    ("BakAi",     ("bakai", "бакай", "бакaй")),
    ("Simbank",   ("simbank", "симбанк", "sim bank")),
    ("O!Bank",    ("o!bank", "о!банк", "o! bank", "о! банк", "o!деньги", "о!деньги", "o!dengi", "o!pay",
                   "мой о!", "мой o!")),                                  # the app is "Мой О! + Банк"
    ("Kompanion", ("kompanion", "компаньон")),
    ("KICB",      ("kicb", "кикб")),
    ("DemirBank", ("demirbank", "demir bank", "демирбанк", "демир банк")),
    ("Eldik",     ("eldik", "элдик", "рск банк", "rsk bank")),
    ("Aiyl Bank", ("aiyl", "айыл", "abank", "a-bank")),
    ("MegaPay",   ("megapay", "мегапэй", "mega pay", "мегапей")),
    ("Optima",    ("optima", "оптима")),
    ("BTB",       ("btb", "бтб", "бай-түшүм", "бай-тушум", "бай түшүм", "бай тушум", "bai-tushum", "bai tushum",
                   "baitushum")),                                         # Bai-Tushum Bank
]


_BANK_RX = [(name, re.compile(r"(?<![a-zа-яё])(?:" + "|".join(re.escape(k) for k in keys) + ")", re.I))
            for name, keys in BANKS]


def detect_bank(*texts: str | None) -> str | None:
    """Check fields in order: the push title wins over the body (the body may name the transfer recipient's bank)."""
    for t in texts:
        if not t:
            continue
        for name, rx in _BANK_RX:
            if rx.search(t):
                return name
    return None


# ---------------------------------------------------------------- text
# Invisible marks some banks put in pushes: bidi controls (Simbank starts every line with U+200E) and the combining
# underline of the som sign "c̲" (c + U+0332).
_INVISIBLE = re.compile("[‎‏‪-‮⁦-⁩̲̳]")


def normalize(s: str) -> str:
    """Invisible marks out, line breaks as \\n (MBANK purchases come with \\r\\n, its top-ups with \\n)."""
    return _INVISIBLE.sub("", s.replace("\r\n", "\n").replace("\r", "\n"))


# ---------------------------------------------------------------- amounts
CURRENCIES = {
    "kgs": "KGS", "сом": "KGS", "сома": "KGS", "сомов": "KGS", "som": "KGS", "c": "KGS", "с": "KGS",
    "usd": "USD", "$": "USD", "eur": "EUR", "€": "EUR",
    "rub": "RUB", "руб": "RUB", "₽": "RUB", "kzt": "KZT", "тг": "KZT", "₸": "KZT",
    "uzs": "UZS", "cny": "CNY", "try": "TRY", "gbp": "GBP", "£": "GBP",
}
_CUR = r"(?P<cur>KGS|USD|EUR|RUB|KZT|UZS|CNY|TRY|GBP|сомов|сома|сом|som|руб|тг|[сc](?=[.,;!)]|[ \t]*(?:\n|$)|[ \t]+[^\w\s])|\$|€|₽|₸|£)"
_NUM = r"(?<![\d:.,])(?P<sign>[-+−]\s?)?(?P<num>\d{1,3}(?:[   ]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)"
AMOUNT_AFTER = re.compile(_NUM + r"\s?" + _CUR, re.I)                       # 1 234,50 KGS
AMOUNT_BEFORE = re.compile(_CUR + r"\s?" + _NUM, re.I)  # KGS 1234.50
BALANCE_KW = re.compile(r"(остаток|баланс|доступно|доступный|balance|available|калдык)", re.I)


def parse_number(s: str) -> Decimal | None:
    s = s.replace(" ", " ").replace(" ", " ").strip()
    # "1 234,50" / "1234.50" / "1,234.50" (the last one is rare but occurs in Wallet with an English locale)
    if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d{1,2})?", s):
        s = s.replace(",", "")
    s = s.replace(" ", "").replace(",", ".")
    try:
        return Decimal(s).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


@dataclass
class Money:
    amount: Decimal
    currency: str
    sign: str | None
    start: int
    end: int


def find_amounts(text: str) -> list[Money]:
    out: list[Money] = []
    taken: list[tuple[int, int]] = []
    for rx in (AMOUNT_AFTER, AMOUNT_BEFORE):
        for m in rx.finditer(text):
            if any(a < m.end() and m.start() < b for a, b in taken):
                continue
            num = parse_number(m.group("num"))
            if num is None:
                continue
            cur = CURRENCIES.get(m.group("cur").lower(), "KGS")
            sign = (m.group("sign") or "").strip().replace("−", "-") or None
            out.append(Money(num, cur, sign, m.start(), m.end()))
            taken.append((m.start(), m.end()))
    out.sort(key=lambda x: x.start)
    return out


def split_amount_balance(text: str, amounts: list[Money]) -> tuple[Money | None, Money | None]:
    """The first amount without a "balance" keyword within ~25 chars before it is the operation amount."""
    main = bal = None
    for m in amounts:
        before = text[max(0, m.start - 25):m.start]
        if BALANCE_KW.search(before):
            bal = bal or m
        elif main is None:
            main = m
    if main is None and amounts and bal is not amounts[0]:
        main = amounts[0]
    return main, bal


# ---------------------------------------------------------------- operation kind
KIND_RULES: list[tuple[str, str, re.Pattern]] = [
    # (direction, kind, regex) — the first match wins
    ("in",  "refund",     re.compile(r"возврат|refund|отмена покупки|reversal", re.I)),
    ("out", "fee",        re.compile(r"комисси|fee\b|обслуживани[ея] карт", re.I)),
    ("out", "withdrawal", re.compile(r"снятие|выдача налич|atm|банкомат", re.I)),
    ("in",  "topup",      re.compile(r"пополнени|пополнен|top.?up|внесение налич", re.I)),
    ("in",  "transfer",   re.compile(r"(входящий|поступил\w*|получен\w*|зачислен\w*)\s+(перевод|платеж|платёж|средств)"
                                     r"|перевод\s+(от|получен)|вам\s+(перевели|отправили)|зачислени|поступлени|received", re.I)),
    ("in",  "other",      re.compile(r"зачислен|поступил|начислен|к[еэ]шб[еэ]к|cashback|\bприход"
                                     r"|заработн\w*\s+плат|зарплат|salary", re.I)),
    ("out", "transfer",   re.compile(r"перевод|отправлен|transfer|p2p|по номеру телефона", re.I)),
    ("out", "payment",    re.compile(r"оплата услуг|платеж|платёж|оплачен\w* услуг|payment", re.I)),
    ("out", "purchase",   re.compile(r"покупка|оплата|оплачено|списан|purchase|pos\b|pay\b|debit|расход", re.I)),
]
NOISE = re.compile(r"\bкод\b|\bcode\b|парол|otp|никому не сообщ|вход в (приложение|аккаунт)|авторизац|"
                   r"акци[яи]|скидк|розыгрыш|обновит|новая версия|"
                   r"подключите|оформите|откройте|успейте|попробуйте|\d+\s?%", re.I)   # ads and offers


def detect_kind(text: str, sign: str | None) -> tuple[str | None, str | None]:
    for direction, kind, rx in KIND_RULES:
        if rx.search(text):
            return direction, kind
    if sign == "-":
        return "out", "purchase"
    if sign == "+":
        return "in", "other"
    return None, None


# ---------------------------------------------------------------- merchant / card
CARD_RX = re.compile(r"(?:\*{1,4}|•{1,4}|x{2,4}|карт[аеыу]\s*(?:№\s*)?\D{0,3})(\d{4})\b|\b\d{4,6}\*{2,8}(\d{4})\b", re.I)
MERCHANT_RX = [
    re.compile(r"(?:место|merchant|магазин|торговая точка|получатель|terminal|терминал|сервис)\s*[:\-]\s*(?P<m>[^\n,;]+)", re.I),
    re.compile(r"(?:покупка|оплата|оплачено|purchase|payment)\b[^\n]*?\s(?:в|at|у)\s+(?P<m>[^\n,;]+)", re.I),
    re.compile(r"\s(?:в|at)\s+(?P<m>[A-ZА-ЯЁ0-9\"«][^\n,;]{1,60})"),
    re.compile(r"(?:на имя|кому|получател[ья])\s+(?P<m>[^\n,;]+)", re.I),
    re.compile(r"(?:\bот|отправитель)\s+(?P<m>[A-ZА-ЯЁ][^\n,;]{1,60})"),
]


def clean_merchant(s: str) -> str | None:
    s = AMOUNT_AFTER.sub("", s)
    s = AMOUNT_BEFORE.sub("", s)
    s = CARD_RX.sub("", s)
    s = re.sub(r"\b(остаток|баланс|доступно|дата|время)\b.*$", "", s, flags=re.I)
    s = re.sub(r"\d{1,2}[./]\d{1,2}([./]\d{2,4})?\s*\d{0,2}:?\d{0,2}", "", s)  # dates/times
    s = re.sub(r"\s+(выполнен\w*|успешно|проведен\w*|прош[её]л\w*|card|карт[аой]\w*|по карте)\b.*$", "", s, flags=re.I)
    s = s.strip(" .:-—–\"«»'\t")
    s = re.sub(r"\s{2,}", " ", s)
    return s[:120] or None


def find_card(text: str) -> str | None:
    m = CARD_RX.search(text)
    return f"*{m.group(1) or m.group(2)}" if m else None


def find_merchant(text: str) -> str | None:
    for rx in MERCHANT_RX:
        m = rx.search(text)
        if m:
            got = clean_merchant(m.group("m"))
            if got and not BALANCE_KW.match(got) and len(got) >= 2:
                return got
    return None


# ---------------------------------------------------------------- bank templates
# Exact formats seen in real pushes (R-003 moves them to rules/*.toml). A template is tried only for its own bank,
# before the heuristics; the groups give amount, optional cur and merchant. direction/kind None: from the keywords.
_AMT = r"(?P<amount>\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)"
_PERSON = r"[^\W\d_]+\s+[^\W\d_]\.(?:\s?[^\W\d_]\.)?"               # "Surname I." / "Surname I.O."


@dataclass(frozen=True)
class Template:
    bank: str
    rx: re.Pattern
    direction: str | None = None
    kind: str | None = None


TEMPLATES: list[Template] = [
    # Simbank: the title is an emoji and the amount in "c" (som), the body's first line is the counterparty,
    # then "Баланс …" and maybe "🎁 Кешбэк …" (not income). 🤑 is money in; 💸 to a person is a transfer;
    # any other emoji (💸 🍞 🍽 …) is a purchase.
    Template("Simbank", re.compile(r"^🤑\s*" + _AMT + r"\s*[cс]\n(?P<merchant>[^\n]+)"), "in", "transfer"),
    Template("Simbank", re.compile(r"^💸\s*" + _AMT + r"\s*[cс]\n(?P<merchant>" + _PERSON + r")[ \t]*(?:\n|$)"),
             "out", "transfer"),
    Template("Simbank", re.compile(r"^[^\w\s]+\s*" + _AMT + r"\s*[cс]\n(?P<merchant>[^\n]+)"), "out", "purchase"),
    # MBANK top-up: "Пополнение: 100 KGS\nCash-in\nОтправитель: <name>\nСчёт: *1234" — the sender, not the channel
    Template("MBANK", re.compile(r"(?m)^Пополнение:\s*" + _AMT + r"\s*(?P<cur>[A-Z]{3})\n[^\n]*\n"
                                 r"Отправитель:\s*(?P<merchant>[^\n]+)")),
    # MBANK: "Перевод: 26 KGS\n<counterparty>\nСчёт: *1234\nДоступно: …" — the kind from the first word;
    # the push may have the title "MBANK" above it, so the pattern starts at any line
    Template("MBANK", re.compile(r"(?m)^[^\n:\d]+:\s*" + _AMT + r"\s*(?P<cur>[A-Z]{3})\n(?P<merchant>[^\n:]+)\n")),
    # O!Bank sends a transfer to a person as a payment: "2000.00 сом оплачено\nСервис: Иван П."
    Template("O!Bank", re.compile(r"^" + _AMT + r"\s*сом оплачено\nСервис:\s*(?P<merchant>" + _PERSON + r")[ \t]*$"),
             "out", "transfer"),
]


def match_template(bank: str | None, text: str) -> ParseResult | None:
    for t in TEMPLATES:
        if t.bank != bank:
            continue
        m = t.rx.search(text)
        if not m:
            continue
        direction, kind = (t.direction, t.kind) if t.direction else detect_kind(text, None)
        amount = parse_number(m.group("amount"))
        if direction is None or amount is None:
            continue
        cur = m.groupdict().get("cur")
        _, bal = split_amount_balance(text, find_amounts(text))
        return ParseResult(status="parsed", bank=bank, card=find_card(text), direction=direction, kind=kind,
                           amount=amount, currency=CURRENCIES.get(cur.lower(), cur) if cur else "KGS",
                           merchant=clean_merchant(m.group("merchant")), balance=bal.amount if bal else None,
                           text=text)
    return None


# ---------------------------------------------------------------- result
@dataclass
class ParseResult:
    status: str                       # parsed | unparsed | ignored
    bank: str | None = None
    card: str | None = None
    direction: str | None = None
    kind: str | None = None
    amount: Decimal | None = None
    currency: str | None = None
    merchant: str | None = None
    balance: Decimal | None = None
    text: str = ""                    # normalized text; category rules are matched against it too
    debug: dict = field(default_factory=dict)

    def as_dict(self):
        return asdict(self)


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def parse_push(push: dict) -> ParseResult:
    title, subtitle, body, raw = (normalize(_s(push.get(k))) for k in ("title", "subtitle", "body", "text"))
    bank_hint, app = _s(push.get("bank")), _s(push.get("app"))
    parts = [p for p in (title, subtitle, body) if p]
    text = "\n".join(parts) if parts else raw
    # the app name goes before the text: a Simbank push may name the sender's bank ("KICB") in its body
    bank = detect_bank(bank_hint, app, title, subtitle, body, raw) or bank_hint or app or None

    hit = match_template(bank, text)
    if hit:
        return hit

    amounts = find_amounts(text)
    main, bal = split_amount_balance(text, amounts)
    if main is None:
        # no amount, no operation: ads, OTP codes, "ticket paid". Kept in raw_events, a reparse can revive it.
        # Not an ad: a notice about an operation that has its own push ("Билет оплачен" next to "5250 сом
        # оплачено"); services attaches it to that operation as its note (D-028).
        notice = None if NOISE.search(text) else (title or body).split("\n")[0][:120] or None
        return ParseResult(status="ignored", bank=bank, text=text, debug={"notice": notice} if notice else {})

    direction, kind = detect_kind(text, main.sign)
    if direction is None:
        if NOISE.search(text):
            return ParseResult(status="ignored", bank=bank, text=text)
        # there is an amount but the kind is unclear — leave it for a human
        return ParseResult(status="unparsed", bank=bank, amount=main.amount, currency=main.currency,
                           balance=bal.amount if bal else None, card=find_card(text), text=text)

    return ParseResult(
        status="parsed", bank=bank, card=find_card(text), direction=direction, kind=kind,
        amount=main.amount, currency=main.currency, merchant=find_merchant(body or text),
        balance=bal.amount if bal else None, text=text,
    )


def parse_wallet(w: dict) -> ParseResult:
    amount_s, merchant, card, name, raw = (_s(w.get(k)) for k in ("amount", "merchant", "card", "name", "text"))
    text = "\n".join(p for p in (merchant, amount_s, card, name) if p) or raw
    amounts = find_amounts(amount_s) or find_amounts(text)
    amount = currency = sign = None
    if amounts:
        amount, currency, sign = amounts[0].amount, amounts[0].currency, amounts[0].sign
    else:
        n = re.search(r"[-−]?\d[\d\s  .,]*", amount_s)
        if n:
            amount, currency = parse_number(n.group(0).lstrip("-−")), "KGS"
            sign = "-" if n.group(0).lstrip()[:1] in "-−" else None
    bank = detect_bank(card, name, raw)
    if amount is None:
        return ParseResult(status="unparsed", bank=bank, card=card or None, merchant=merchant or None, text=text)
    direction, kind = ("in", "refund") if sign == "+" or re.search(r"возврат|refund", text, re.I) else ("out", "purchase")
    return ParseResult(status="parsed", bank=bank, card=card or None, direction=direction, kind=kind,
                       amount=amount, currency=currency or "KGS", merchant=merchant or None, text=text)


def parse_event(source: str, payload: dict) -> ParseResult:
    if source == "wallet":
        return parse_wallet(payload.get("wallet") or {})
    if source == "push":
        return parse_push(payload.get("push") or {})
    return ParseResult(status="unparsed")
