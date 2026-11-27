"""Event ingestion, categorization, Apple Pay + bank push merge, reparse. Other links between events: links.py."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from psycopg import Connection

from . import config, links, notify
from .parser import PARSER_VERSION, ParseResult, parse_event

log = logging.getLogger("tracker")

KIND_CATEGORY = {"transfer": "transfers", "withdrawal": "cash", "fee": "fees"}   # category codes (D-026)


def parse_ts(v) -> datetime:
    if isinstance(v, str) and v.strip():
        s = v.strip().replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(s)
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    return datetime.now(timezone.utc)


def pick_category(c: Connection, user_id: int | None, r: ParseResult | dict) -> int | None:
    get = (lambda k: r.get(k)) if isinstance(r, dict) else (lambda k: getattr(r, k))
    kind, direction = get("kind"), get("direction")
    if kind in KIND_CATEGORY:
        row = c.execute("select id from categories where code = %s", (KIND_CATEGORY[kind],)).fetchone()
        return row["id"] if row else None
    if direction != "out":
        return None
    hay = f"{get('merchant') or ''} {get('text') or ''}".lower()
    if not hay.strip():
        return None
    row = c.execute(
        """select category_id from merchant_rules
           where (user_id = %(u)s or user_id is null) and position(pattern in %(h)s) > 0
           order by priority, length(pattern) desc limit 1""",
        {"u": user_id, "h": hay},
    ).fetchone()
    return row["category_id"] if row else None


def dedup(c: Connection, tx_id: int):
    """One Apple Pay purchase yields two events: Wallet and the bank push. Merge them (D-005):
    the Wallet row is primary (cleaner merchant), bank/card/balance are filled from the push, the push -> duplicate."""
    t = c.execute("select * from transactions where id = %s", (tx_id,)).fetchone()
    if not t or t["status"] != "parsed" or t["direction"] != "out" or t["source"] not in ("push", "wallet"):
        return
    other = "push" if t["source"] == "wallet" else "wallet"
    m = c.execute(
        """select * from transactions o
           where o.id <> %(id)s and o.source = %(other)s and o.status = 'parsed' and o.direction = 'out'
             and o.amount = %(amount)s and o.currency = %(currency)s
             and abs(extract(epoch from o.occurred_at - %(ts)s)) <= %(win)s
             and (case when %(uid)s::bigint is not null then o.user_id = %(uid)s else o.device_id = %(dev)s end)
             and not exists (select 1 from transactions d where d.duplicate_of = o.id)
           order by abs(extract(epoch from o.occurred_at - %(ts)s)) limit 1""",
        {"id": t["id"], "other": other, "amount": t["amount"], "currency": t["currency"], "ts": t["occurred_at"],
         "win": config.settings.parser.dedup_window_sec, "uid": t["user_id"], "dev": t["device_id"]},
    ).fetchone()
    if not m:
        return
    wallet, push = (t, m) if t["source"] == "wallet" else (m, t)
    c.execute(
        """update transactions w set
             bank = coalesce(w.bank, p.bank), card = coalesce(p.card, w.card), balance = coalesce(w.balance, p.balance),
             merchant = coalesce(w.merchant, p.merchant),
             category_id = case when w.category_manual then w.category_id else coalesce(w.category_id, p.category_id) end,
             updated_at = now()
           from transactions p where w.id = %s and p.id = %s""",
        (wallet["id"], push["id"]),
    )
    c.execute("update transactions set status = 'duplicate', duplicate_of = %s, updated_at = now() where id = %s",
              (wallet["id"], push["id"]))
    # the Wallet row got bank/card from the push: refresh its bot message if it already has one (D-022)
    notify.enqueue(c, "tx_sync", wallet["id"])


def link(c: Connection, tx_id: int):
    """The other events of the same action (D-028): a transfer between own accounts, a notice push."""
    out_id = links.pair_transfer(c, tx_id)
    if out_id:
        notify.enqueue(c, "tx_sync", out_id)   # one message for the pair, on the outgoing half
    op_id = links.attach_notice(c, tx_id)
    if op_id:
        t = c.execute("select * from transactions where id = %s", (op_id,)).fetchone()
        if t["category_id"] is None and not t["category_manual"]:
            cat = pick_category(c, t["user_id"], {**t, "text": t["note"]})   # "Билет оплачен" may name the category
            c.execute("update transactions set category_id = %s where id = %s", (cat, op_id))
        notify.enqueue(c, "tx_sync", op_id)


def ingest(c: Connection, device: dict, body: dict) -> dict:
    source = body.get("source")
    event_id = str(body.get("event_id") or "")[:128] or f"srv-{datetime.now(timezone.utc).isoformat()}"
    occurred_at = parse_ts(body.get("occurred_at"))
    raw = c.execute(
        """insert into raw_events (device_id, event_id, source, occurred_at, shortcut_version, payload)
           values (%s, %s, %s, %s, %s, %s) on conflict (device_id, event_id) do nothing returning id""",
        (device["id"], event_id, source, occurred_at, str(body.get("shortcut_version") or ""), json.dumps(body, ensure_ascii=False)),
    ).fetchone()
    c.execute(
        """update devices set last_seen_at = now(), shortcut_version = coalesce(%s, shortcut_version),
             kinds = case when %s = any(kinds) then kinds else array_append(kinds, %s) end
           where id = %s""",
        (body.get("shortcut_version"), "bank" if source == "push" else source, "bank" if source == "push" else source, device["id"]),
    )
    if raw is None:
        return {"duplicate": True}

    try:
        r = parse_event(source, body)
    except Exception:  # the parser must not break ingestion — the raw event is already stored
        log.exception("parse failed raw_event=%s", raw["id"])
        r = ParseResult(status="unparsed")
    r = links.check_direction(c, r, device["user_id"], device["id"], occurred_at)

    cat = pick_category(c, device["user_id"], r) if r.status == "parsed" else None
    tx = c.execute(
        """insert into transactions (raw_event_id, device_id, user_id, source, occurred_at, bank, card, direction, kind,
                                     amount, currency, merchant, balance, category_id, status, parser_version, note)
           values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) returning id""",
        (raw["id"], device["id"], device["user_id"], source, occurred_at, r.bank, r.card, r.direction, r.kind,
         r.amount, r.currency, r.merchant, r.balance, cat, r.status, PARSER_VERSION, r.debug.get("notice")),
    ).fetchone()
    dedup(c, tx["id"])
    link(c, tx["id"])
    if device["user_id"]:
        # sent by the bot worker after a delay, so a Wallet event and its bank push merge first (D-018, D-022)
        notify.enqueue(c, "tx_new", tx["id"], delay=config.settings.telegram.notify_delay_sec)
    return {"duplicate": False, "transaction_id": tx["id"], "status": r.status,
            "amount": str(r.amount) if r.amount is not None else None, "currency": r.currency, "merchant": r.merchant}


def reparse(c: Connection, user_id: int) -> dict:
    """Reparse all of the user's transactions not edited by hand (after a rules change, D-002)."""
    rows = c.execute(
        """select t.id, t.user_id, t.device_id, t.occurred_at, t.category_manual, t.status, e.source, e.payload
           from transactions t join raw_events e on e.id = t.raw_event_id
           where t.user_id = %s and not t.edited and t.status in ('parsed', 'unparsed')
           order by t.occurred_at, t.id""",   # in time order: the balance check reads the previous balance
        (user_id,),
    ).fetchall()
    changed = 0
    for row in rows:
        r = links.check_direction(c, parse_event(row["source"], row["payload"]), row["user_id"], row["device_id"],
                                  row["occurred_at"], row["id"])
        cat = pick_category(c, user_id, r) if r.status == "parsed" else None
        c.execute(
            """update transactions set bank=%s, card=%s, direction=%s, kind=%s, amount=%s, currency=%s, merchant=%s,
                 balance=%s, status=%s, parser_version=%s, updated_at=now(),
                 category_id = case when category_manual then category_id else %s end
               where id = %s""",
            (r.bank, r.card, r.direction, r.kind, r.amount, r.currency, r.merchant, r.balance, r.status,
             PARSER_VERSION, cat, row["id"]),
        )
        if r.status == "parsed":
            dedup(c, row["id"])
            link(c, row["id"])
        changed += 1
    return {"reparsed": changed}


def apply_merchant_rule(c: Connection, user_id: int, merchant: str, category_id: int) -> int:
    pattern = merchant.strip().lower()
    c.execute(
        """insert into merchant_rules (user_id, pattern, category_id, priority) values (%s, %s, %s, 10)
           on conflict ((coalesce(user_id, 0)), pattern) do update set category_id = excluded.category_id""",
        (user_id, pattern, category_id),
    )
    cur = c.execute(
        """update transactions set category_id = %s, updated_at = now()
           where user_id = %s and lower(merchant) = %s and not category_manual""",
        (category_id, user_id, pattern),
    )
    return cur.rowcount
