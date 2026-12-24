"""Bot messages about operations (D-018, D-022): the outbox queue, rendering, and the worker step.

Ingestion only inserts an `outbox` row in its own DB transaction; `process_once` (run by `app.worker`) talks to
Telegram. Job kinds:
- `tx_new`     — a new operation: send a message if the user wants this kind, or edit an existing one;
- `tx_sync`    — the operation changed (merge, edit in the Mini App): edit its message if there is one;
- `tx_deleted` — the row is gone: replace the message with `payload.text`.
"""
from __future__ import annotations

import html
import json
import logging
from decimal import Decimal
from zoneinfo import ZoneInfo

from psycopg import Connection

from . import config, telegram, vault
from .i18n import category_name, t as t_
from .telegram import TelegramError

log = logging.getLogger("tracker.notify")
MAX_ATTEMPTS = 8
KIND_EMOJI = {"expense": "💸", "income": "💰", "transfer": "↔️", "withdrawal": "💵", "unparsed": "❓"}
OWN_EMOJI = "🔁"   # a transfer between the owner's own accounts (D-028)


def classify(t: dict) -> str | None:
    """Which notification setting an operation falls under (`config.NOTIFY_KINDS`)."""
    if t.get("status") == "unparsed":
        return "unparsed"
    if t.get("status") != "parsed":
        return None
    if t.get("kind") == "transfer" or t.get("pair_id"):
        return "transfer"
    if t.get("kind") == "withdrawal":
        return "withdrawal"
    return {"out": "expense", "in": "income"}.get(t.get("direction"))


def wanted(user_notify: list[str] | None) -> set[str]:
    return set(config.settings.telegram.notify_default if user_notify is None else user_notify)


def fmt_amount(amount, currency: str | None, direction: str | None = None, lang: str | None = None) -> str:
    a = Decimal(amount)
    s = f"{a:,.2f}" if a % 1 else f"{a:,.0f}"
    s = s.replace(",", "\0").replace(".", t_(lang, "num.decimal")).replace("\0", t_(lang, "num.group"))
    sign = {"out": "−", "in": "+"}.get(direction or "", "")
    return f"{sign}{s} {currency or ''}".strip()


def load(c: Connection, tx_id: int) -> dict | None:
    t = vault.open_tx(c.execute(
        """select t.*, c.name as category, c.code as category_code, c.emoji as category_emoji,
                  u.telegram_user_id, u.notify, u.lang, p.bank as pair_bank,
                  e.payload as raw_payload, e.enc as raw_enc
           from transactions t
           join users u on u.id = t.user_id
           left join categories c on c.id = t.category_id
           left join raw_events e on e.id = t.raw_event_id
           left join transactions p on p.id = t.pair_id
           where t.id = %s""", (tx_id,)).fetchone())
    if t:
        body = vault.open_raw(t, "raw_payload", "raw_enc")
        t.pop("raw_payload", None)
        t["raw_title"] = vault.dig(body, "push", "title")
        texts = (vault.dig(body, *k) for k in (("push", "body"), ("push", "text"), ("wallet", "merchant")))
        t["raw_text"] = next((x for x in texts if x is not None), None)
    return t


def is_pair_half(t: dict) -> bool:
    """The incoming half of a transfer between own accounts: its outgoing half carries the message (D-028)."""
    return bool(t.get("pair_id")) and t.get("direction") == "in"


def render(t: dict) -> str:
    """Message text (HTML) in the user's language (D-025). Every value from a notification or the DB is escaped."""
    e, lang = html.escape, t.get("lang")
    kind = classify(t) or "expense"
    if config.settings.telegram.notify_detail == "short":
        body = f"{KIND_EMOJI[kind]} {e(t_(lang, 'bot.short'))}"
        if t.get("note"):
            body += f"\n📝 {e(t_(lang, 'bot.hasNote'))}"   # the note itself stays out of the chat, like the amount
    elif kind == "unparsed":
        lines = [f"❓ <b>{e(t_(lang, 'bot.unparsed'))}</b>"]
        if t.get("amount") is not None:
            lines.append(e(fmt_amount(t["amount"], t.get("currency"), lang=lang)))
        raw = "\n".join(x for x in (t.get("raw_title"), t.get("raw_text")) if x)
        if raw:
            lines.append(f"<blockquote>{e(raw[:600])}</blockquote>")
        body = "\n".join(lines)
    elif t.get("pair_id"):
        banks = (t.get("bank"), t.get("pair_bank"))
        route = " → ".join(x or "?" for x in (banks if t.get("direction") == "out" else banks[::-1]))
        body = "\n".join([f"{OWN_EMOJI} <b>{e(fmt_amount(t['amount'], t.get('currency'), lang=lang))}</b>",
                          e(t_(lang, "bot.ownTransfer")), e(route)])
        if t.get("note"):
            body += f"\n📝 {e(t['note'])}"
    else:
        title = t.get("merchant") or t_(lang, f"kind.{t.get('kind') or 'other'}")
        category = category_name(lang, t.get("category_code"), t.get("category"))
        meta = [f"{t.get('category_emoji') or '🏷'} {category}" if category else None,
                t.get("bank"), t.get("card")]
        amount = fmt_amount(t["amount"], t.get("currency"), t.get("direction"), lang)
        lines = [f"{KIND_EMOJI[kind]} <b>{e(amount)}</b>", e(title), e(" · ".join(x for x in meta if x))]
        if t.get("note"):
            lines.append(f"📝 {e(t['note'])}")
        body = "\n".join(lines).rstrip()
    when = t["occurred_at"].astimezone(ZoneInfo(config.settings.server.tz_display)).strftime("%d.%m %H:%M")
    return f"{body}\n<i>{when}</i>"


def render_deleted(t: dict, label_key: str = "bot.rejected") -> str:
    return f"❌ <b>{html.escape(t_(t.get('lang'), label_key))}</b>\n<s>{render(t)}</s>"


def edit_button(tx_id: int, label: str) -> dict:
    url = f"{config.settings.server.public_url}/?tx={tx_id}"
    # web_app buttons need HTTPS; a plain link keeps local development usable
    return {"text": label, "web_app": {"url": url}} if url.startswith("https://") else {"text": label, "url": url}


def main_keyboard(t: dict) -> dict:
    """An operation counts as soon as it arrives, so there is no Accept: the first row is the note and Reject (D-032)."""
    i, lang = t["id"], t.get("lang")
    reject = {"text": t_(lang, "bot.btnReject"), "callback_data": f"r:{i}"}
    if classify(t) == "unparsed":
        return {"inline_keyboard": [[edit_button(i, t_(lang, "bot.btnSort")), reject]]}
    note = {"text": t_(lang, "bot.btnNote"), "callback_data": f"n:{i}"}
    second = ({"text": t_(lang, "bot.btnNotOwn"), "callback_data": f"u:{i}"} if t.get("pair_id")
              else {"text": t_(lang, "bot.btnCategory"), "callback_data": f"c:{i}"})
    return {"inline_keyboard": [[note, reject], [second, edit_button(i, t_(lang, "bot.btnEdit"))]]}


def category_keyboard(c: Connection, t: dict) -> dict:
    cats = c.execute("""select id, name, code, emoji from categories where user_id is null or user_id = %s
                        order by sort, name""", (t["user_id"],)).fetchall()
    lang = t.get("lang")
    btns = [{"text": f"{x['emoji'] or '•'} {category_name(lang, x['code'], x['name'])}"[:40],
             "callback_data": f"s:{t['id']}:{x['id']}"} for x in cats]
    rows = [btns[k:k + 2] for k in range(0, len(btns), 2)]
    rows.append([{"text": t_(t.get("lang"), "bot.btnBack"), "callback_data": f"b:{t['id']}"}])
    return {"inline_keyboard": rows}


# ------------------------------------------------------------------ queue
def enqueue(c: Connection, kind: str, tx_id: int | None = None, payload: dict | None = None, delay: float = 0):
    c.execute("""insert into outbox (kind, transaction_id, payload, not_before)
                 values (%s, %s, %s, now() + make_interval(secs => %s))""",
              (kind, tx_id, json.dumps(payload or {}, ensure_ascii=False), delay))


def enqueue_deleted(c: Connection, t: dict):
    """Call before deleting the row: the job keeps what's needed to update the chat message."""
    full = load(c, t["id"]) if "telegram_user_id" not in t else t
    if full and full.get("tg_message_id"):
        enqueue(c, "tx_deleted", t["id"], {"chat_id": full["tg_chat_id"], "message_id": full["tg_message_id"],
                                           **vault.text_payload(full["user_id"], render_deleted(full, "bot.deleted"))})


# ------------------------------------------------------------------ worker step
def allowed_chat(t: dict) -> bool:
    return bool(t.get("telegram_user_id")) and t["telegram_user_id"] in config.settings.telegram.allowed_user_ids


def edit(chat_id: int, message_id: int, text: str, keyboard: dict | None):
    try:
        telegram.call("editMessageText", chat_id=chat_id, message_id=message_id, text=text, parse_mode="HTML",
                      reply_markup=keyboard or {"inline_keyboard": []})
    except TelegramError as e:
        if not e.not_modified:
            raise


def sync_tx(c: Connection, kind: str, tx_id: int):
    t = load(c, tx_id)
    if not t or t["status"] == "duplicate" or is_pair_half(t) or not allowed_chat(t):
        return  # deleted, merged into another row (that row's job handles the message), or no chat
    # rows that got a message and then joined this one: a bank push merged into this Wallet row, the incoming half
    # of a transfer between own accounts. The first message is adopted, any other one says where the operation went.
    others = c.execute("""select id, tg_chat_id, tg_message_id from transactions
                          where (duplicate_of = %(id)s or (pair_id = %(id)s and direction = 'in'))
                            and tg_message_id is not null order by id""", {"id": t["id"]}).fetchall()
    for o in others:
        c.execute("update transactions set tg_chat_id = null, tg_message_id = null where id = %s", (o["id"],))
        if not t["tg_message_id"]:
            c.execute("update transactions set tg_chat_id = %s, tg_message_id = %s where id = %s",
                      (o["tg_chat_id"], o["tg_message_id"], t["id"]))
            t["tg_chat_id"], t["tg_message_id"] = o["tg_chat_id"], o["tg_message_id"]
            continue
        try:
            edit(o["tg_chat_id"], o["tg_message_id"], f"{OWN_EMOJI} <i>{html.escape(t_(t.get('lang'), 'bot.merged'))}</i>",
                 None)
        except TelegramError as e:
            if not e.gone:
                raise
    if t["tg_message_id"]:
        try:
            edit(t["tg_chat_id"], t["tg_message_id"], render(t), main_keyboard(t))
        except TelegramError as e:
            if not e.gone:
                raise
        return
    if kind == "tx_new" and classify(t) in wanted(t["notify"]):
        msg = telegram.call("sendMessage", chat_id=t["telegram_user_id"], text=render(t), parse_mode="HTML",
                            reply_markup=main_keyboard(t))
        c.execute("update transactions set tg_chat_id = %s, tg_message_id = %s where id = %s",
                  (msg["chat"]["id"], msg["message_id"], t["id"]))


def handle(c: Connection, job: dict):
    if job["kind"] in ("tx_new", "tx_sync"):
        sync_tx(c, job["kind"], job["transaction_id"])
    elif job["kind"] == "tx_deleted":
        p = job["payload"]
        try:
            edit(p["chat_id"], p["message_id"], vault.open_text(p), None)
        except TelegramError as e:
            if not e.gone:
                raise


def process_once(c: Connection) -> bool:
    """Handle one due job in its own DB transaction. Returns False when the queue has nothing due."""
    job = c.execute("""select * from outbox where done_at is null and not_before <= now()
                       order by not_before, id limit 1 for update skip locked""").fetchone()
    if not job:
        c.rollback()
        return False
    try:
        handle(c, job)
        c.execute("update outbox set done_at = now(), attempts = attempts + 1, last_error = null where id = %s",
                  (job["id"],))
    except Exception as e:  # a Telegram error or a bug: retry later, never spin on one job
        c.rollback()
        attempts = job["attempts"] + 1
        if isinstance(e, TelegramError):
            log.warning("outbox %s (%s) attempt %s: %s", job["id"], job["kind"], attempts, e)
        else:
            log.exception("outbox %s (%s) attempt %s failed", job["id"], job["kind"], attempts)
        retry_after = e.retry_after if isinstance(e, TelegramError) else None
        if attempts >= MAX_ATTEMPTS:
            c.execute("update outbox set attempts = %s, last_error = %s, done_at = now() where id = %s",
                      (attempts, str(e)[:500], job["id"]))
        else:
            delay = retry_after or min(10 * 2 ** attempts, 3600)
            c.execute("""update outbox set attempts = %s, last_error = %s,
                           not_before = now() + make_interval(secs => %s) where id = %s""",
                      (attempts, str(e)[:500], delay, job["id"]))
    c.commit()
    return True
