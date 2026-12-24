"""One bank action, several events (D-028). The Apple Pay + bank push merge lives in `services.dedup` (D-005);
here:
- the direction from the balance: a bank that writes no "in"/"out" word (Simbank) still sends the balance after
  the operation, and the previous balance of the same account tells which way the money went;
- a transfer between the owner's own accounts: the outgoing transfer in one bank and the incoming one of the same
  amount in another bank, close in time, are linked by `pair_id`; neither counts as spending or income;
- a notice: a push without an amount ("Билет оплачен") next to an operation of the same bank becomes its note.
"""
from __future__ import annotations

from datetime import datetime

from psycopg import Connection

from . import config, vault
from .parser import ParseResult

PAGE = 50
OWNER = "(case when %(uid)s::bigint is not null then o.user_id = %(uid)s else o.device_id = %(dev)s end)"


def check_direction(c: Connection, r: ParseResult, user_id: int | None, device_id: str | None, at: datetime,
                    tx_id: int | None = None) -> ParseResult:
    """Previous balance ± amount = this balance: take the direction from it. No exact match changes nothing."""
    if r.status != "parsed" or r.balance is None or r.amount is None or not r.bank:
        return r
    prev, skip, rows = None, 0, [{}] * PAGE
    while prev is None and len(rows) == PAGE:    # card and balance may be sealed (D-034): newest first, page by page
        rows = c.execute(
            f"""select o.card, o.balance, o.enc from transactions o
                where o.source = 'push' and o.bank = %(bank)s and o.currency = %(cur)s and o.occurred_at <= %(at)s
                  and o.id is distinct from %(self)s and {OWNER}
                order by o.occurred_at desc, o.id desc limit {PAGE} offset %(skip)s""",
            {"bank": r.bank, "cur": r.currency, "at": at, "self": tx_id, "uid": user_id, "dev": device_id,
             "skip": skip}).fetchall()
        prev = next((o for o in map(vault.open_tx, rows) if o["card"] == r.card and o["balance"] is not None), None)
        skip += PAGE
    if not prev:
        return r
    delta = r.balance - prev["balance"]
    direction = "in" if delta == r.amount else "out" if delta == -r.amount else None
    if direction and direction != r.direction:
        r.direction = direction
        if r.kind != "transfer":
            r.kind = "other" if direction == "in" else "purchase"
        r.debug["direction_from_balance"] = True
    return r


def pair_transfer(c: Connection, tx_id: int) -> int | None:
    """Link an outgoing transfer with an incoming one of the same amount in another bank. Returns the outgoing id."""
    t = vault.open_tx(c.execute("select * from transactions where id = %s", (tx_id,)).fetchone())
    if (not t or t["status"] != "parsed" or t["pair_id"] or t["edited"] or not t["bank"]
            or t["source"] not in ("push", "wallet")):
        return None
    if t["direction"] == "out" and t["kind"] == "transfer":
        want, kinds = "in", ["transfer", "topup"]
    elif t["direction"] == "in" and t["kind"] in ("transfer", "topup"):
        want, kinds = "out", ["transfer"]
    else:
        return None
    near = c.execute(
        f"""select o.id, o.amount, o.enc from transactions o
            where o.id <> %(id)s and o.status = 'parsed' and o.pair_id is null and not o.edited
              and o.source in ('push', 'wallet') and o.direction = %(want)s and o.kind = any(%(kinds)s)
              and o.currency = %(cur)s and o.bank is not null and o.bank <> %(bank)s
              and abs(extract(epoch from o.occurred_at - %(at)s)) <= %(win)s and {OWNER}
            order by abs(extract(epoch from o.occurred_at - %(at)s)), o.id""",
        {"id": t["id"], "want": want, "kinds": kinds, "cur": t["currency"], "bank": t["bank"],
         "at": t["occurred_at"], "win": config.settings.parser.transfer_window_sec,
         "uid": t["user_id"], "dev": t["device_id"]},
    ).fetchall()
    m = next((o for o in map(vault.open_tx, near) if o["amount"] == t["amount"]), None)
    if not m:
        return None
    c.execute("""update transactions set pair_id = case when id = %(a)s then %(b)s else %(a)s end, updated_at = now()
                 where id in (%(a)s, %(b)s)""", {"a": t["id"], "b": m["id"]})
    return t["id"] if want == "in" else m["id"]


def attach_notice(c: Connection, tx_id: int) -> int | None:
    """Join a notice push (an `ignored` row with a note) and a payment of the same bank. Returns the payment's id.

    Only an outgoing purchase or payment takes a notice: "Билет оплачен" describes a payment, and an incoming
    transfer a few seconds earlier must not take it. A row that already has a note keeps it."""
    t = vault.open_tx(c.execute("select * from transactions where id = %s", (tx_id,)).fetchone())
    if not t or not t["bank"]:
        return None
    p = {"id": t["id"], "bank": t["bank"], "at": t["occurred_at"], "win": config.settings.parser.notice_window_sec,
         "uid": t["user_id"], "dev": t["device_id"]}
    near = f"""o.id <> %(id)s and o.bank = %(bank)s and abs(extract(epoch from o.occurred_at - %(at)s)) <= %(win)s
               and {OWNER} order by abs(extract(epoch from o.occurred_at - %(at)s)), o.id"""
    if t["status"] == "ignored" and t["note"] and t["duplicate_of"] is None:
        notice = t
        ops = c.execute(f"""select o.* from transactions o where o.status = 'parsed' and o.direction = 'out'
                            and o.kind in ('purchase', 'payment') and {near}""", p).fetchall()
        op = next((o for o in map(vault.open_tx, ops) if o["note"] is None), None)
    elif t["status"] == "parsed" and t["direction"] == "out" and t["kind"] in ("purchase", "payment") and not t["note"]:
        op = t
        notices = c.execute(f"""select o.* from transactions o where o.status = 'ignored'
                                and o.duplicate_of is null and {near}""", p).fetchall()
        notice = next((o for o in map(vault.open_tx, notices) if o["note"] is not None), None)
    else:
        return None
    if not op or not notice:
        return None
    vault.update_tx(c, op["id"], note=notice["note"])
    c.execute("update transactions set duplicate_of = %s where id = %s", (op["id"], notice["id"]))
    return op["id"]
