"""Encryption of what an operation says (R-036, D-034): amount, balance, merchant, card, note, the raw event, a user's
own merchant rules and the text of a deleted operation waiting in the outbox.

AES-256-GCM with a key per user, derived from `TRACKER_DATA_KEY`. The key is on the server but not in the database, so
psql, dumps and backups show no operations; root on the server can still decrypt. With `database.encrypt = false` new
rows are plain; sealed rows are read either way, so both kinds may live side by side.

SQL can't see sealed values: filter and sum them in Python, after `open_tx`.
"""
from __future__ import annotations

import base64
import hmac
import json
import os
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from psycopg import Connection

from . import config

FIELDS = ("amount", "balance", "merchant", "card", "note")   # the sealed columns of `transactions`
MONEY = ("amount", "balance")
TX_COLUMNS = ", ".join(f"t.{f}" for f in FIELDS) + ", t.enc"
VERSION = b"\x01"
HEADER, NONCE = 9, 12     # version + user id; the id is in the blob, so a row opens without knowing whose it is
PAD = 64                  # the length of a blob must not tell one merchant from another


def enabled() -> bool:
    return config.settings.database.encrypt


@lru_cache(maxsize=1024)
def _derive(master: str, purpose: bytes, user_id: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None,
                info=b"tracker/" + purpose + b"/" + str(user_id).encode()).derive(bytes.fromhex(master))


def seal(context: str, user_id: int | None, value) -> bytes:
    """`context` names the place (table) the value belongs to: a blob moved to another one doesn't open."""
    uid = user_id or 0
    data = json.dumps(value, ensure_ascii=False, default=str).encode("utf-8", "surrogatepass")
    data += b" " * (-len(data) % PAD)
    head, nonce = VERSION + uid.to_bytes(8, "big"), os.urandom(NONCE)
    return head + nonce + AESGCM(_derive(config.data_key(), b"data", uid)).encrypt(nonce, data, head + context.encode())


def unseal(context: str, blob: bytes):
    blob = bytes(blob)
    if blob[:1] != VERSION:
        raise config.ConfigError("encrypted data of an unknown version: the code is older than the data")
    head, nonce = blob[:HEADER], blob[HEADER:HEADER + NONCE]
    key = _derive(config.data_key(), b"data", int.from_bytes(head[1:], "big"))
    try:
        data = AESGCM(key).decrypt(nonce, blob[HEADER + NONCE:], head + context.encode())
    except InvalidTag:
        raise config.ConfigError("TRACKER_DATA_KEY does not open the encrypted data: it is another key, "
                                 "or the data was changed") from None
    return json.loads(data.decode("utf-8", "surrogatepass"))


# ------------------------------------------------------------------ transactions
def tx_columns(user_id: int | None, values: dict) -> dict:
    """The values of FIELDS + `enc` to store."""
    v = {f: values.get(f) for f in FIELDS}
    if not enabled():
        return {**v, "enc": None}
    for f in MONEY:
        if v[f] is not None:      # what numeric(14,2) does to a plain value (invariant 5)
            v[f] = Decimal(v[f]).quantize(Decimal("0.01"), ROUND_HALF_UP)
            if abs(v[f]) >= 10 ** 12:
                raise ValueError(f"{f} is out of range")
    return {**dict.fromkeys(FIELDS), "enc": seal("transactions", user_id, v)}


def open_tx(row: dict | None) -> dict | None:
    """Fill the sealed values of a row selected with `enc` in place, and drop `enc`."""
    if row and (blob := row.pop("enc", None)) is not None:
        v = unseal("transactions", blob)
        row.update({f: Decimal(v[f]) if f in MONEY and v[f] is not None else v[f] for f in FIELDS})
    return row


def open_all(rows: list[dict]) -> list[dict]:
    return [open_tx(r) for r in rows]


def update_tx(c: Connection, tx_id: int, **changes):
    """Change some of FIELDS. A sealed row is one blob, so it is read, changed and written whole, under a lock."""
    row = open_tx(c.execute(f"select t.user_id, {TX_COLUMNS} from transactions t where id = %s for update",
                            (tx_id,)).fetchone())
    if row:
        c.execute("""update transactions set amount = %(amount)s, balance = %(balance)s, merchant = %(merchant)s,
                       card = %(card)s, note = %(note)s, enc = %(enc)s, updated_at = now() where id = %(id)s""",
                  {**tx_columns(row["user_id"], {**row, **changes}), "id": tx_id})


# ------------------------------------------------------------------ raw events
def raw_columns(user_id: int | None, body: dict) -> dict:
    if enabled():
        return {"payload": None, "enc": seal("raw_events", user_id, body)}
    return {"payload": json.dumps(body, ensure_ascii=False), "enc": None}


def open_raw(row: dict, payload: str = "payload", enc: str = "enc") -> dict | None:
    """The event body of a row; `enc` is dropped from it."""
    blob = row.pop(enc, None)
    return row.get(payload) if blob is None else unseal("raw_events", blob)


def dig(body: dict | None, part: str, key: str) -> str | None:
    """`payload->part->>key`: text, or None when it is missing."""
    section = (body or {}).get(part)
    v = section.get(key) if isinstance(section, dict) else None
    return v if v is None or isinstance(v, str) else json.dumps(v, ensure_ascii=False)


# ------------------------------------------------------------------ a user's own merchant rules
def rule_columns(user_id: int, pattern: str) -> dict:
    if not enabled():
        return {"pattern": pattern, "enc": None}
    mac = hmac.new(_derive(config.data_key(), b"rule", user_id), pattern.encode(), "sha256").hexdigest()
    return {"pattern": f"hmac:{mac}", "enc": seal("merchant_rules", user_id, pattern)}


def open_rule(row: dict) -> dict:
    if (blob := row.pop("enc", None)) is not None:
        row["pattern"] = unseal("merchant_rules", blob)
    return row


# ------------------------------------------------------------------ the text of a queued message
def text_payload(user_id: int | None, text: str) -> dict:
    if enabled():
        return {"text_enc": base64.b64encode(seal("outbox", user_id, text)).decode()}
    return {"text": text}


def open_text(payload: dict) -> str:
    return unseal("outbox", base64.b64decode(payload["text_enc"])) if "text_enc" in payload else payload["text"]


# ------------------------------------------------------------------ start and conversion
def check(c: Connection):
    """On start: the key is there and opens what is already sealed. A new key next to old data must not start writing."""
    if enabled():
        config.data_key()
    for table in ("transactions", "raw_events", "merchant_rules"):
        row = c.execute(f"select enc from {table} where enc is not null order by id desc limit 1").fetchone()
        if row:
            unseal(table, row["enc"])


def reseal(c: Connection) -> dict:
    """Bring every row to the current `database.encrypt`: seal the plain ones or open the sealed ones. Each row is
    read back and compared; any difference raises, so the caller's transaction changes nothing. The only place that
    updates raw_events (invariant 2): the body stays the same, only its storage changes."""
    on, n = enabled(), {"raw_events": 0, "transactions": 0, "merchant_rules": 0, "outbox": 0}
    todo = "enc is null" if on else "enc is not null"
    c.execute("lock table raw_events, transactions, merchant_rules, outbox in share row exclusive mode")

    def same(before, after, table: str, row_id: int):
        if before != after:
            raise RuntimeError(f"{table} {row_id}: the converted row reads differently, nothing was changed")

    for r in c.execute(f"""select e.id, e.payload, e.enc, d.user_id from raw_events e
                           join devices d on d.id = e.device_id where e.{todo}""").fetchall():
        body = open_raw(r)
        c.execute("update raw_events set payload = %(payload)s, enc = %(enc)s where id = %(id)s",
                  {**raw_columns(r["user_id"], body), "id": r["id"]})
        same(body, open_raw(c.execute("select payload, enc from raw_events where id = %s", (r["id"],)).fetchone()),
             "raw_events", r["id"])
        n["raw_events"] += 1

    pick = f"select t.id, t.user_id, {TX_COLUMNS} from transactions t where"
    for r in c.execute(f"{pick} t.{todo}").fetchall():
        open_tx(r)
        c.execute("""update transactions set amount = %(amount)s, balance = %(balance)s, merchant = %(merchant)s,
                       card = %(card)s, note = %(note)s, enc = %(enc)s where id = %(id)s""",
                  {**tx_columns(r["user_id"], r), "id": r["id"]})
        same(r, open_tx(c.execute(f"{pick} t.id = %s", (r["id"],)).fetchone()), "transactions", r["id"])
        n["transactions"] += 1

    for r in c.execute(f"select id, user_id, pattern, enc from merchant_rules where user_id is not null and {todo}"
                       ).fetchall():
        open_rule(r)
        c.execute("update merchant_rules set pattern = %(pattern)s, enc = %(enc)s where id = %(id)s",
                  {**rule_columns(r["user_id"], r["pattern"]), "id": r["id"]})
        same(r, open_rule(c.execute("select id, user_id, pattern, enc from merchant_rules where id = %s",
                                    (r["id"],)).fetchone()), "merchant_rules", r["id"])
        n["merchant_rules"] += 1

    for r in c.execute("""select o.id, o.payload, u.id as user_id from outbox o
                          left join users u on u.telegram_user_id = (o.payload->>'chat_id')::bigint
                          where jsonb_exists(o.payload, %s)""", ("text" if on else "text_enc",)).fetchall():
        text = open_text(r["payload"])
        rest = {k: v for k, v in r["payload"].items() if k not in ("text", "text_enc")}
        c.execute("update outbox set payload = %s where id = %s",
                  (json.dumps({**rest, **text_payload(r["user_id"], text)}, ensure_ascii=False), r["id"]))
        same(text, open_text(c.execute("select payload from outbox where id = %s", (r["id"],)).fetchone()["payload"]),
             "outbox", r["id"])
        n["outbox"] += 1
    return n


def scrub(c: Connection):
    """After `reseal`, on an autocommit connection: rewrite the tables, so no old row versions stay in their files,
    and refresh the planner statistics, which keep sample values of every column."""
    for table in ("raw_events", "transactions", "merchant_rules", "outbox"):
        c.execute(f"vacuum (full, analyze) {table}")
