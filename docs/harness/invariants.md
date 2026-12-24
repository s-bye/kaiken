# Invariants — never break these

1. **Shortcut API contract** `/shortcut/v1` (D-001, D-020). A shortcut installed on the phone never updates itself:
   the server stays compatible with every shortcut version in use; v1 only gets additive changes, anything else ships
   as `/shortcut/v2`. Every response is JSON with `ok` (the shortcut can't see HTTP status). Any contract change
   needs the owner's approval.
2. **`raw_events` is append-only** (D-002): no `update`, no `delete`. It is the source of truth for reparse.
   One exception (D-034): `app.cli reseal` changes how a body is stored, plain or encrypted, never the body itself.
3. **Migrations**: never edit an applied file. A schema change is a new `migrations/NNN_description.sql`.
4. **Manual edits** (`edited`, `category_manual`) are never touched by reparse.
5. **Money**: `Decimal` in Python and `numeric(14,2)` in the DB, never `float`. Amount > 0, the sign is `direction`.
6. **Time**: `timestamptz`; day and month boundaries in `TZ_DISPLAY` (Asia/Bishkek).
7. **Event ingestion makes no external network calls**: nothing goes to Telegram or other APIs inside the request (D-018).
8. **UI**: every string from notifications or the DB is rendered through `esc()`.
9. **Privacy**: no real notification texts, names, card numbers, balances, tokens or `.env` in the repo.
   Amounts, balances, merchants, cards, notes and raw events are written and read only through `app/vault.py` (D-034);
   SQL never filters or sums them.
   Fixtures are anonymized but keep the format (digit count, spaces/NBSP, punctuation).
10. **Own work only** (D-001): no third-party shortcut files, texts, names or icons in the repo;
    our shortcuts are described only by our own spec.

Every invariant that a test can check must have a test (the suite is rebuilt in R-028).
Found an uncovered one — add a test.
