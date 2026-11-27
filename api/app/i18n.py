"""Words for server-side texts (bot messages, buttons) from the Mini App's own dictionaries (D-024, D-025).

`static/i18n/index.json` lists the languages and the default; `static/i18n/<code>.json` holds the words.
A missing key falls back to the default language, then to the key itself. Plural objects take their `other` form
(server texts have no counts).
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

DIR = Path(__file__).resolve().parent.parent / "static" / "i18n"


@lru_cache(maxsize=1)
def index() -> dict:
    return json.loads((DIR / "index.json").read_text(encoding="utf-8"))


def codes() -> list[str]:
    return [lang["code"] for lang in index()["languages"]]


def default() -> str:
    return index()["default"]


def pick(*candidates: str | None) -> str:
    """The first supported language among candidates ("en", "en-GB", Telegram's language_code), else the default."""
    for c in candidates:
        c = (c or "").strip().lower()
        for code in (c, c.split("-")[0]):
            if code and code in codes():
                return code
    return default()


@lru_cache(maxsize=None)
def _words(code: str) -> dict:
    return json.loads((DIR / f"{code}.json").read_text(encoding="utf-8"))


def category_name(lang: str | None, code: str | None, name: str | None) -> str | None:
    """A default category (with a code, D-026) in the user's language; the user's own category as named."""
    if code:
        key = f"category.{code}"
        v = t(lang, key)
        if v != key:
            return v
    return name


def t(lang: str | None, key: str, **values) -> str:
    v = _words(pick(lang)).get(key, _words(default()).get(key, key))
    if isinstance(v, dict):
        v = v.get("other") or next(iter(v.values()))
    for k, x in values.items():
        v = v.replace("{" + k + "}", str(x))
    return v
