# Decisions

<!--
RULES FOR AGENTS
- This is the architecture decision log (ADR-lite). Read it before changing an affected area:
  if a task contradicts an accepted decision, stop and ask the owner instead of changing it silently.
- New decision: `## D-NNN Title` with the fields below. ID = current max + 1, never reused.
- Record a decision when the choice is not obvious, expensive to roll back, or a future agent might "fix" it unknowingly.
  Don't record the obvious (variable names, formatting).
- The log is append-only. Don't rewrite accepted decisions: add a new one with `Supersedes: D-NNN`
  and change only the old one's status to `superseded by D-MMM`.
- Statuses: `proposed` (the agent proposes, the owner decides) → `accepted` | `rejected`; `superseded by D-NNN`.
  Decisions touching the shortcut API contract, the DB schema or security are recorded by the agent as `proposed`
  and not implemented until the owner confirms.
- Fields: Date · Status · Author (owner / agent) · Context · Decision · Alternatives · Consequences · Related (R-, files).
-->

## D-001 Own iOS Shortcuts and own API contract
- Date: 2026-11-14 · Status: accepted · Author: owner (details — agent)
- Context: events come from iOS Shortcuts on the owner's phone (bank notification trigger, Apple Wallet transaction
  trigger). The shortcuts and their protocol must be entirely the project's own work.
- Decision:
  - the owner builds the shortcuts by hand in the Shortcuts app on iPhone from the project's step-by-step spec
    (`shortcuts/README.md`, R-023);
  - no third-party shortcut files, texts, names or icons in the repo;
  - the API contract is designed in R-023 as a separate decision (`proposed` until the owner confirms);
  - a shortcut installed on the phone never updates itself → the server stays compatible with the installed
    shortcut versions; contract changes only through versioning;
  - goals for the contract: the event during which registration happens is not lost; an idempotency key derived from
    content (R-018); the source app / bank is passed explicitly if the trigger allows it (to verify on the device),
    otherwise one automation per bank with an explicit bank code.
- Consequences: there is no ingestion endpoint until R-023; `services.ingest` is ready to be called from it.
- Related: R-023, R-018, D-006.

## D-002 Immutable raw_events journal + reparse
- Date: 2026-11-13 · Status: accepted · Author: agent
- Context: KG bank push formats are unknown; the rules will keep changing.
- Decision: the raw request body is stored in `raw_events` (jsonb, `unique(device_id, event_id)` — idempotency);
  `transactions` is derived from it. Reparse recomputes fields except rows with `edited=true`;
  the category is kept when `category_manual=true`.
- Consequences: `raw_events` is never updated or deleted. When the rules change — bump `PARSER_VERSION` and reparse.

## D-003 Postgres + plain SQL, no ORM
- Date: 2026-11-13 · Status: accepted · Author: agent
- Context: the owner is a DBA (Postgres/ClickHouse); the service is small.
- Decision: psycopg 3 (sync, pool), SQL right in the code, numbered migrations `migrations/NNN_*.sql`,
  applied on startup under an advisory lock and tracked in `schema_migrations`.
- Consequences: a new migration is a new file; existing ones are never edited. Sync FastAPI endpoints in the
  threadpool are enough at personal scale.

## D-004 Events before pairing are accepted
- Date: 2026-11-13 · Status: superseded by D-020 · Author: agent
- Decision: `transactions.user_id` is null until the device is paired; on pairing the rows get the `user_id`
  and categories from the user's rules.
- Consequences: nothing is lost between installing the shortcuts and pairing.

## D-005 Merging Apple Pay + bank push
- Date: 2026-11-13 · Status: accepted · Author: agent
- Context: one Apple Pay purchase = a Wallet event + a bank push.
- Decision: a `wallet`/`push` pair, both `parsed`/`out`, same amount and currency, |Δt| ≤ `DEDUP_WINDOW_SEC` (300 s),
  same owner; the closest one in time. The Wallet row is primary (clean merchant); bank/card/balance are filled
  from the push; the push → `duplicate`, `duplicate_of`.
- Alternatives: matching by merchant — names differ between the push and Wallet.
- Consequences: two real purchases of the same amount within 5 minutes, one via Apple Pay and one by card,
  get merged by mistake. Rare, accepted.

## D-006 The bank is detected from the notification text
- Date: 2026-11-13 · Status: accepted · Author: agent
- Context: events carry no source app id (may change with our own shortcuts, D-001).
- Decision: bank keywords with a left word boundary (`simbank` ≠ `mbank`); fields are checked in order,
  the title wins over the body (the body may name the recipient's bank). Wallet: the bank comes from the card name.
- Consequences: a new bank = an entry in `BANKS` in `parser.py` (later in `rules/*.toml`, D-015) + a test.

## D-007 Categorization by substring rules with priority
- Date: 2026-11-13 · Status: accepted · Author: agent
- Decision: `merchant_rules(pattern → category)`, matched against `lower(merchant + text)`; personal rules have
  priority 10, defaults 100; on a tie the longer pattern wins. Transfers, withdrawals and fees get a category by kind,
  not by merchant. Income has no category.
- Alternatives: an ML classifier — overkill at the start.

## D-008 Hashing: sha256 for tokens, scrypt for passwords
- Date: 2026-11-13 · Status: accepted (passwords and sessions — superseded by D-013) · Author: agent
- Decision: device secrets (32 bytes), session tokens and pairing codes are high-entropy, so sha256 + `compare_digest`;
  passwords — scrypt (stdlib, n=2^14). Tokens come from `token_urlsafe`.

## D-009 Caddy for TLS
- Date: 2026-11-13 · Status: accepted · Author: agent
- Decision: Caddy with automatic Let's Encrypt, a 64 KB body limit, HSTS. uvicorn runs with `--proxy-headers`
  to see the real client IP.

## D-010 In-process rate limit
- Date: 2026-11-13 · Status: accepted (temporary) · Author: agent
- Decision: a simple sliding counter per IP (login: 10 per 10 min), separate in each worker.
- Consequences: with 2 workers the effective limit doubles and resets on restart. Improvement — R-011.

## D-011 Monthly totals: transfers apart from spending, Asia/Bishkek boundaries
- Date: 2026-11-13 · Status: accepted · Author: agent
- Decision: "Spent" = `out` without `kind='transfer'`; transfers and income are separate figures; totals per currency
  (KGS is the main one). Month and day boundaries in `TZ_DISPLAY` (Asia/Bishkek), storage in `timestamptz`.
- Consequences: transfers between the owner's own accounts still count as transfers and income — R-004.

## D-012 Frontend: Telegram Mini App, vanilla JS without a build
- Date: 2026-11-13 · Status: accepted · Author: owner
- Context: the UI is needed on the phone, next to the bot that already takes part in pairing.
- Decision: the frontend is a Telegram Mini App on the same domain (HTTPS required). The current SPA in `static/`
  (vanilla JS + CSS, no framework or npm, same origin as the API) is adapted, not rewritten: `telegram-web-app.js`,
  colors from `themeParams` (`--tg-theme-*`), `BackButton`/`MainButton`/`HapticFeedback`, insets from
  `contentSafeAreaInset`; CSV via `WebApp.downloadFile` or a file from the bot (`sendDocument`).
  Every string from notifications still goes through `esc()`.
- Alternatives: a separate website with login (the current code) — stays until the Mini App is ready.
- Consequences: a dependency on Telegram (bot, webhook, token). Auth — D-013.
- Related: R-014, R-015.

## D-013 Auth and pairing via Telegram (initData + startapp), whitelist
- Date: 2026-11-13 · Status: accepted 2026-11-14 by the owner (device pairing — superseded by D-020) · Author: agent
- Context: with a Mini App, login/password and cookies are redundant; cookies in Telegram's iOS WebView are unreliable.
- Decision:
  - every `/api/*` request carries `Authorization: tma <initData>`; the server checks the HMAC
    (`secret = HMAC_SHA256(key="WebAppData", msg=bot_token)`, `hash` over the sorted fields) and `auth_date` freshness;
  - the user is created from the Telegram profile on first login; `users.telegram_user_id bigint unique` replaces
    `login/password_hash`; the `sessions` table, scrypt and `/api/login` go away;
  - **whitelist** of Telegram user ids in the config (D-019) — anyone can open the bot;
  - the pairing link returned when a shortcut registers = `https://t.me/<bot>/<app>?startapp=<code>`
    (or `?start=<code>`); the 64-char `[A-Za-z0-9_-]` limit leaves no room for `device_id`, so the device is found
    by code: an index on `pair_code_hash`;
  - webhook `POST /tg/webhook` checks `X-Telegram-Bot-Api-Secret-Token`.
- Alternatives: Telegram Login Widget — overkill for a Mini App.
- Consequences: CSRF is not relevant (a header, not a cookie). The `users` schema change is a separate migration.
- Related: R-014, R-016, D-008.

## D-014 Hosting: Hetzner VPS 4 GB, systemd, no Docker
- Date: 2026-11-14 · Status: accepted (Postgres version — superseded by D-021; Docker as a second path — D-031) · Author: owner (details — agent)
- Context: the owner installs services on the VPS directly, not via docker compose; the dev machine has no Docker either.
- Decision:
  - Hetzner Cloud, 4 GB RAM; the OS (Ubuntu LTS / Debian) and architecture (x86 CX / ARM CAX) are chosen in R-001;
  - Postgres 17 from PGDG, Caddy from its official apt repository, the API on Python 3.12+ in a venv under a dedicated
    system user, uvicorn under systemd (`Restart=always`, logs in journald); the bot is a separate unit or the same
    process (decided in R-014);
  - memory budget: Postgres `shared_buffers=1GB`, `effective_cache_size=2.5GB`, `work_mem=16MB`, `max_connections=30`;
    API 2 workers + bot ~150 MB; Caddy ~30 MB; OS ~300 MB;
  - Postgres listens on localhost / a unix socket only; Hetzner Cloud Firewall: 22 (own IP if possible), 80, 443;
  - backups: `pg_dump` by cron or a systemd timer, encrypted, stored off the VPS (Storage Box);
    Hetzner snapshots are a disk image, not a consistent dump;
  - secrets in an environment file with mode 0600 read by systemd (`EnvironmentFile`); settings in the config (D-019);
  - units, Caddyfile, install/update and backup scripts live in `deploy/` (R-001).
- Alternatives: docker compose — rejected by the owner. Docker as a second path — two deploy paths drift apart
  without CI; can come back for open source later.
- Consequences: Postgres and Caddy are updated via apt; x86 and ARM are supported equally. Local development runs
  on a native Postgres. Latency Bishkek ↔ EU ~100–150 ms — fine for the shortcuts and the Mini App.
- Related: R-001, R-013, D-009.

## D-015 Parsing rules in rules/*.toml, not in code
- Date: 2026-11-13 · Status: accepted (idea — owner; format — agent, refined in R-003) · Author: owner, agent
- Context: keywords and regexes are hardcoded in `parser.py`; changing a rule means changing code.
- Decision:
  - `rules/banks.toml` (TOML: `tomllib` is in the stdlib since Python 3.11, and Go can read it), loaded on startup,
    with a file `version`;
  - **level 1 — templates** `[[template]]` per bank and operation type: a stable `id`, bank code, title filter,
    body regex with named groups (`amount`, `currency`, `merchant`, `card`, `balance`), `direction`, `kind`;
  - **level 2 — heuristics** (the current logic): banks/keywords, kinds by priority, noise, balance words — also
    from the file;
  - every template must have `[[template.example]]` entries with `expect` — these are tests: an invalid file is not
    loaded, CI goes red;
  - regexes are **RE2-compatible** only (no lookbehind); boundary checks (word boundary, "a time is not an amount")
    live in the engine;
  - personal category rules stay in the DB (`merchant_rules`), default merchants go to `rules/merchants.toml`.
- Alternatives: rules in a DB table — harder to review and test; YAML — an extra dependency.
- Consequences: changing rules = editing toml + an example + the changelog, no code changes.
- Related: R-003, R-017.

## D-016 Canonical transaction schema v1 and frozen parsed records
- Date: 2026-11-13 · Status: proposed · Author: agent (at the owner's request)
- Context: stored records must not change when the rules are updated later.
- Decision — three layers:
  - `raw_events` — the request body as is, never changes (D-002);
  - `transactions` — the canonical record **v1**, changed only by migrations: `occurred_at`, `bank` (a code from
    a closed list: `mbank`, `bakai`, `obank` … not a display name), `card` (4 digits), `direction`, `kind`,
    `amount` (> 0, the sign is `direction`), `currency` (ISO 4217), `merchant`, `balance`, **`rule_id`, `rules_version`**;
  - `rules/*.toml` — change freely, versioned;
  - `kind` gets a new value **`declined`** (insufficient funds, limit) — not counted as spending;
  - **parsed records are frozen**: reparse by default touches only `unparsed` and `rule_id = 'heuristic'`;
    a full reparse is explicit, with a "before → after" diff first;
  - `occurred_at` — the time from the notification text when the bank includes it; otherwise the time the shortcut ran.
- Consequences: a migration (new columns, the `kind` enum, `bank` to codes). Targeted reparse by `rule_id` when
  a template turns out wrong.
- Related: R-017, D-002.

## D-017 Backend language: Python now, Go as a possible port; Rust rejected
- Date: 2026-11-13 · Status: proposed · Author: agent
- Context: rewriting in Rust or Go was discussed.
- Decision: Python until R-003/R-017 are done (fast iteration on the rules). If ported — to **Go**: `net/http` + `pgx`
  + `sqlc`, a static binary; the HTTP-level contract tests (R-028) run against the new binary; the DB schema and
  migrations stay; `rules/*.toml` is reused (hence RE2, D-015).
- Alternatives: Rust (`axum` + `sqlx`) — performance isn't needed at tens of events a day, iteration is slower;
  the `regex` crate has no lookbehind either. Rejected for this project.
- Related: R-021.

## D-018 Bot notifications: asynchronous, after commit
- Date: 2026-11-13 · Status: accepted 2026-11-23 by the owner · Author: agent
- Context: the shortcut waits for the ingestion response synchronously; a slow `api.telegram.org` must not delay
  or break it.
- Decision: the ingestion endpoint only writes to the DB and enqueues a job (an `outbox` table in Postgres,
  `select … for update skip locked`); a separate worker sends the messages. A Telegram error doesn't affect ingestion.
  Bot messages are not end-to-end encrypted: a detail setting — full (amount, merchant) or "new expense, open the app".
- Related: R-019.

## D-019 All settings in one config file, secrets only in the environment
- Date: 2026-11-14 · Status: accepted 2026-11-23 by the owner · Author: agent (requirement — owner)
- Context: the project is planned to go open source. Settings are scattered: env vars in `config.py` and constants in
  code (rate limits, TTLs, the merge window). The bot (token, name, Mini App, whitelist) and parsing rules are coming —
  everything must be configurable without changing code.
- Decision:
  - one `config.toml` (TOML — `tomllib` in the stdlib, the same format as `rules/*.toml`, D-015); the repo has
    `config.example.toml` with every key, its default and a comment; `config.toml` is in `.gitignore`;
  - sections: `[server]` (public_url, tz_display, body and rate limits), `[database]`, `[telegram]` (bot_username,
    mini_app, `allowed_user_ids` — the whitelist, notification detail), `[parser]` (rules_dir, dedup_window_sec),
    `[shortcut]` (pairing code TTL; contract settings from R-023);
  - **secrets only from the environment** (`DATABASE_URL`, `TRACKER_BOT_TOKEN`, `TRACKER_WEBHOOK_SECRET`): the config
    can be shown or committed to a private fork, secrets cannot; a secret key found in the toml is a load error;
  - any key can be overridden by `TRACKER_<SECTION>_<KEY>` (tests, CI); the config path is `TRACKER_CONFIG`;
  - validated on startup (pydantic, already a dependency): a wrong type or a missing required key → the service
    doesn't start and says why; without `config.toml` — defaults + env;
  - parsing rules stay in `rules/*.toml` (D-015); the config only holds their path.
- Alternatives: env vars only (as now) — awkward for lists (the whitelist) and nesting; YAML — an extra dependency;
  secrets in the same toml with mode 0600 — simpler, but easier to commit or show by accident.
- Consequences: `config.py` becomes a loader; the current env vars (`DATABASE_URL`, `COOKIE_SECURE`, …) keep working
  as overrides during the transition.
- Related: R-024, D-013, D-014, D-015.

## D-020 Shortcut API contract v1: a device token pasted into the shortcut
- Date: 2026-11-14 · Status: accepted 2026-11-14 by the owner · Author: agent
- Context: D-001 — own shortcuts, built by hand from our spec. The Shortcuts action "Get Contents of URL" gives no
  reliable access to the HTTP status and Shortcuts has no try/catch, so a shortcut can only branch on fields of the
  JSON response. A registration round-trip from the phone adds failure modes: the event of the registration run,
  credentials stored in a file, recovery when the file is lost.
- Decision:
  - **Credentials:** a device token `<device_id>.<secret>` is created by the logged-in user in the UI
    (Settings → Devices → "Add iPhone"; later in the Mini App) and shown once; the owner pastes it into a Text action
    at the top of each shortcut. One token per phone, shared by both shortcuts. The device is bound to the user
    at creation — no pairing step. Storage: the existing `devices.id` + `secret_hash` (sha256, D-008), no migration.
    Revoking = rotating the secret; the data stays (R-025).
  - **Endpoints** (prefix `/shortcut/v1`):
    - `POST /shortcut/v1/events` — one event;
    - `GET /shortcut/v1/ping` — checks the token, returns `{"ok": true, "device": "<name>"}`; used while building
      the shortcut.
  - **Auth:** `Authorization: Bearer <token>`.
  - **Request** (JSON, ≤ 32 KB; every field is a string; unknown fields are ignored):
    ```json
    {"shortcut_version": "1", "source": "push", "event_id": "2026-11-14T10:00:00+06:00-48213",
     "occurred_at": "2026-11-14T10:00:00+06:00",
     "push":   {"bank": "", "app": "", "title": "", "subtitle": "", "body": ""},
     "wallet": {"amount": "", "merchant": "", "card": "", "name": ""}}
    ```
    `source` = `push` | `wallet`; only the object of that source is required. `event_id` is generated once per run
    and reused on a resend → idempotency via `raw_events unique(device_id, event_id)` (D-002); if it is missing,
    the server generates one (no idempotency). `push.bank` — a bank code when the automation is per bank;
    `push.app` — the source app id if the trigger exposes it (to verify on the device, D-006).
  - **Response:** always JSON with `ok`; the shortcut branches only on it.
    - `200 {"ok": true, "duplicate": false, "status": "parsed|unparsed|ignored", "amount": "450.00",
      "currency": "KGS", "merchant": "…"}`;
    - `200 {"ok": true, "duplicate": true}` — a resend;
    - `401 {"ok": false, "error": "unauthorized"}` — a wrong or rotated token;
    - `400 {"ok": false, "error": "bad_request", "message": "…"}` — invalid JSON or `source`.
  - **Compatibility** (invariant 1): v1 only gets additive changes (new optional fields in the request or response);
    anything else → `/shortcut/v2`, with v1 kept while old shortcuts are installed. `shortcut_version` is stored
    in `raw_events` for diagnostics.
  - The old code-based pairing (`/pair`, `POST /api/pair`) is removed; the `pair_code_*` columns stay until the next
    schema migration.
- Alternatives: auto-registration on the first run, credentials in an iCloud Drive file, pairing via a Telegram link
  (D-013) — more steps on the phone, the registration run still has to deliver its event, a lost file needs recovery
  logic; saving one copy-paste of a token doesn't pay for that in a hand-built shortcut.
- Consequences: R-023 no longer depends on R-014 — it works with the current web UI. If accepted, the pairing part
  of D-013 (startapp code, `pair_code_hash` index) is superseded; R-014 keeps the bot and the webhook, and the bot may
  issue tokens later. The token sits in the shortcut as plain text: the spec warns never to share the shortcut with
  the token inside. If the server is unreachable, the action fails and the event is lost (no try/catch) — R-008.
- Related: R-023, R-014, R-018, R-025, D-001, D-002, D-006, D-008, D-013.

## D-021 Postgres 18 from PGDG
- Date: 2026-11-23 · Status: accepted · Author: owner (details — agent)
- Context: D-014 named Postgres 17 from PGDG; the VPS came with Postgres 17.12 from the Debian 13 repository and no
  important data. PGDG also ships 19.0 by now.
- Decision: Postgres 18 from the PGDG apt repository; the existing 17 cluster is upgraded in place with
  `pg_upgradecluster -m upgrade` after a full `pg_dumpall` (`deploy/postgres-upgrade.sh`). Dev machines and CI use 18 too.
- Alternatives: keep Debian's 17 — fewer moving parts, but the owner wants 18; 19.0 — a fresh major, its first release.
- Consequences: Postgres updates come from PGDG, not Debian security; the old 17 cluster is dropped by hand after
  the check. Everything else in D-014 stands.
- Related: R-001, R-007, D-014.

## D-022 Expense review in the bot chat: accept, edit, reject
- Date: 2026-11-23 · Status: accepted, the Accept button superseded by D-032 · Author: owner (details — agent)
- Context: every event is written to the DB as before; the owner wants to review new operations right in the bot chat.
- Decision:
  - after ingestion an `outbox` job is queued with a delay (`telegram.notify_delay_sec`, 30 s) so the Wallet event and
    the bank push merge first (D-005) and one message is sent; a merged push's message is adopted by the Wallet row;
  - which operations are sent is a per-user setting `users.notify` (`expense`, `income`, `transfer`, `withdrawal`,
    `unparsed`); null = `telegram.notify_default` from the config (`expense`, `unparsed`); edited in the Mini App;
  - buttons: **Accept** sets `transactions.confirmed_at` (the Mini App can filter unconfirmed); **Category** picks
    a category in the chat (`category_manual`); **Edit** opens the Mini App on the operation; **Reject** deletes the
    `transactions` row — `raw_events` stays (D-002), and reparse only updates existing rows, so it doesn't come back;
  - edits and deletes made in the Mini App update the chat message through the same outbox;
  - only the whitelisted owner of the operation can press the buttons.
- Alternatives: reject as a status (`rejected`) — keeps the row, but the owner wants a real delete; send immediately —
  two messages per Apple Pay purchase.
- Consequences: migration 002 (`users.notify`, `transactions.confirmed_at`, `tg_chat_id`/`tg_message_id`, `outbox`).
- Related: R-019, R-015, D-005, D-013, D-018.

## D-023 Names: DB roles `app` / `app_test`, test database `test-db`, bot token in `TG_TOKEN`
- Date: 2026-11-23 · Status: accepted · Author: owner (details — agent)
- Decision:
  - production: role `app` owns database `tracker` and is the only role that writes; it logs in with a password over
    127.0.0.1 (`DATABASE_URL` in `/etc/tracker/env`); `CONNECT` on `tracker` is revoked from `PUBLIC`;
    the earlier role `tracker` (peer auth) is renamed to `app` by `deploy/install.sh`, keeping ownership;
  - tests: role `app_test` owns database `test-db` and nothing else (`deploy/test-db.sh`, password in the runner's
    `~/.pgpass`); the suite refuses a database without `test` as a word in its name;
  - the bot token is `TG_TOKEN` (not `TRACKER_BOT_TOKEN` as written in D-019); the other secrets keep their names.
- Consequences: the OS user `tracker` still runs the services; the DB role name no longer matches it, so peer auth
  is not used. Rotating the DB password = delete the `DATABASE_URL` line and rerun `install.sh`.
- Related: R-001, R-028, D-019, D-021.

## D-024 Mini App languages: one dictionary file per language
- Date: 2026-11-23 · Status: accepted (the per-device choice — superseded by D-025) · Author: owner (details — agent)
- Context: the owner wants Russian and English in the Mini App, chosen by the user, with languages easy to change and
  to add separately.
- Decision:
  - every UI word lives in `api/static/i18n/<code>.json` (flat keys; plural forms as `{one, few, many, other}` objects
    picked by `Intl.PluralRules`); `api/static/i18n/index.json` lists the languages and the default (`ru`);
    a new language = one dictionary file + one line in the index, no code change; a missing key falls back to the
    default language;
  - the choice is per device (`localStorage`), first guess = Telegram's `language_code`, else the default;
    numbers, dates and months follow the language's locale; times stay in Asia/Bishkek (invariant 6);
  - outside Telegram the page shows nothing (owner, 2026-11-23); server error texts and bot messages stay Russian
    for now.
- Alternatives: the language stored on the user row — follows the user across devices and could drive bot messages,
  but needs a migration (proposed to the owner separately).
- Related: R-030, D-012.

## D-025 The language is stored on the user; the bot writes in it
- Date: 2026-11-23 · Status: accepted · Author: owner (details — agent)
- Supersedes: D-024 in part (the choice per device).
- Decision: `users.lang` (migration 003) holds the language code; on the first Mini App visit it is filled from
  Telegram's `language_code` when that language exists, else the default; the choice in «Ещё» saves it
  (`PUT /api/settings/lang`). The Mini App, bot messages, buttons and answers use it; `/start` from a stranger uses
  their Telegram language. Server texts come from the same `static/i18n/<code>.json` (`bot.*`, `num.*` keys, read by
  `app/i18n.py`), so a new language is still one file and one index line; no DB constraint lists the codes.
- Consequences: default category names are data (Russian seeds) and stay as stored; API error texts are still
  Russian; the menu button label is set once in the default language by `cli tg-setup`, `/start` descriptions per
  language.
- Related: R-030, D-022, D-024.

## D-026 Default categories have codes; their names come from the dictionaries
- Date: 2026-11-23 · Status: accepted · Author: owner (details — agent)
- Context: in English the bot and the Mini App showed the seeded Russian category names — they are data, not UI words.
- Decision: migration 004 gives the 16 default categories (`user_id is null`) a stable `code` (`groceries`, `cafes`,
  …, unique); their names are `category.<code>` in `static/i18n/<lang>.json` and the stored name is the fallback;
  a user's own category has no code and is shown as named. Kind-based categories (transfers, cash, fees) are found
  by code, not by name. CSV headers follow the user's language too.
- Consequences: a new default category needs a code and a word in every dictionary (a test checks it).
- Related: R-030, D-007, D-025.

## D-027 Mini App look: "Soft" in the Telegram theme's colours, Geist served by us
- Date: 2026-11-23 · Status: accepted · Author: owner (details — agent)
- Context: the owner compared three styles on the design canvas (Soft / high-end-visual-design, Minimal, Brutalist) and
  picked Soft with Telegram's colours, then Geist over the system font (SF Pro) side by side.
- Decision:
  - shape from Soft: double-bezel cards (an inner core on a shell with a hairline, drawn with box-shadow spreads so
    the radii stay concentric), a floating glass tab island (the current tab is an accent pill with its label),
    pill buttons, chips and search, soft pill chart bars, a 52px headline amount, a staggered rise when a view opens,
    spring easing `cubic-bezier(.32,.72,0,1)` for press and motion;
  - colours stay the user's Telegram theme (D-012): page, cards, text, hint, the button colour as the one accent,
    destructive red; Soft surfaces (shell, hairline, glow) are derived from them; Telegram's `colorScheme` drives
    the dark variants;
  - Geist (SIL OFL 1.1) as variable woff2 files in `static/fonts/geist/` (Latin, Latin Extended, Cyrillic,
    ~61 KB) with its licence — no request to Google Fonts when the Mini App opens;
  - small caps-style eyebrows from the skill are not used: labels stay sentence case, 13px and up (R-030).
- Consequences: the canvas «Tracker Mini App» holds the reference screens; changes to the look start there.
- Related: R-030, D-012, D-024.

## D-028 Events of one bank action are linked, not parsed one by one
- Date: 2026-11-25 · Status: accepted · Author: owner (details — agent)
- Context: the first dump (R-003) showed one action giving several pushes: a transfer between the owner's own
  accounts is an outgoing push in one bank and an incoming one in another (the incoming one counted as income);
  O!Bank sends "Билет оплачен" without an amount next to "5250.00 сом оплачено"; Simbank writes no word for the
  direction, only an emoji and the balance after the operation.
- Decision:
  - an outgoing transfer and an incoming transfer or top-up of the same amount and currency, in different banks,
    within `parser.transfer_window_sec` (120 s), are a pair: `transactions.pair_id` points both ways (migration 005).
    Both rows stay (each bank's balance), neither counts as spending or income; the bot posts one message on the
    outgoing half ("Simbank → O!Bank") with a "Not my own transfer" button that splits the pair and marks both rows
    edited, so a reparse doesn't link them again; Reject and delete remove both halves;
  - a push without an amount that is not an ad or a code is a notice: stored as an `ignored` row with the text in
    `note`, joined to the nearest outgoing purchase or payment of the same bank within `parser.notice_window_sec`
    (60 s) — the payment takes it as its note, the notice row gets `duplicate_of`;
  - the direction from the balance: when the previous push of the same bank and card has a balance and
    previous ± amount equals the new balance exactly, that decides `in`/`out`; otherwise the parser's guess stays.
- Consequences: two unrelated transfers of the same amount in the same two minutes are linked by mistake — the
  button splits them. A missed push breaks the balance chain only until the next one.
- Related: R-003, D-005, D-022.

## D-030 Keep-alive connections to the Bot API, switchable in the config
- Date: 2026-11-27 · Status: accepted · Author: owner (details — agent)
- Context: every Bot API call opened a new TCP + TLS connection: ~95 ms from the VPS, most of it the handshake.
  A bot reply is one to three calls. Profiling showed the parser at ~60 µs per event, so porting it (to Rust,
  fast-anything) would not be felt; the network is where the time goes.
- Decision: `telegram.call` takes a connection from a small pool (at most 4 idle, the webhook runs calls in
  parallel threads) and returns it after the call. `telegram.keepalive_idle_sec` (default 120) closes a connection
  unused that long, at the next call or by a background thread; `0` turns keep-alive off (a new connection per call,
  `Connection: close`). A reused connection that Telegram has already closed fails before the request is read —
  that one call is sent again on a new connection; a fresh connection that fails is an error, as before.
- Consequences: measured from the VPS: ~95 ms per call without, ~37 ms with a warm connection. The connections are
  the bot's, shared by all users, so the setting is per server, not per user: busy hours reuse them, quiet hours
  close them. Each process (API, bot worker) has its own pool.
- Related: R-014, R-019, D-018.

## D-031 Docker for development and as a second way to deploy
- Date: 2026-11-27 · Status: accepted · Author: owner (details — agent)
- Context: a second developer joins; running the e2e suite needs a Postgres the dev machines don't have, and a
  new server is easier to set up with compose than with `install.sh`. D-014 kept Docker out because two deploy
  paths drift apart without CI — CI now exists (R-007).
- Decision:
  - one `Dockerfile` (python:3.13-slim, non-root uid 10001), targets `dev` (with test dependencies, api/ mounted
    for live reload) and `runtime` (the default; app, migrations, static only);
  - `compose.yaml` in the root for development: Postgres 18 with a separate `test-db`, the API on 127.0.0.1:8000,
    `tests` and the bot worker as profiles;
  - `deploy/docker/compose.yaml` for a server: Postgres 18 (D-014's memory settings, its own volume, no published
    port), the API (2 workers, read-only root, no capabilities), the worker, Caddy with automatic TLS; secrets in
    `deploy/docker/.env`, settings in `deploy/docker/config.toml`, both outside git;
  - the systemd setup (`deploy/install.sh`) stays and keeps working; the current VPS moves only when the owner
    decides (`deploy/docker/README.md` has the steps);
  - CI validates both compose files, builds the runtime image and runs the whole suite in the dev container.
- Consequences: two deploy paths to keep in step — a change to the units or the Caddyfile needs the same change in
  the Docker files (CI catches what it can). The image is built on the server (`--build`); a registry can come later.
- Related: D-014, D-019, D-021, R-001, R-007, R-028.

## D-032 No Accept: an operation counts at once; a note from the chat instead
- Date: 2026-11-27 · Status: accepted · Author: owner (details — agent)
- Supersedes: D-022, the Accept button only.
- Context: `confirmed_at` never changed any total: an operation counts from the moment it arrives. Accept only
  added a tap to every message, and a note, the thing the owner wants to add quickly, was hidden in the Mini App
  under «Подробнее».
- Decision:
  - the bot's first row is **📝 Note** and **Reject**; the Mini App drops «Подтвердить операцию», the unconfirmed
    filter and the dot; `confirmed_at` stays in the schema and the API, unused by the UI; an Accept button under
    a message sent before this still works;
  - 📝 sends a prompt in reply mode (`force_reply`) as a reply to the operation message, remembered in
    `note_prompts` (migration 006); the user's reply to it, or to the operation message itself, becomes the note;
    the reply and the prompt are deleted and the operation message is redrawn with the note; `-` clears it; a new
    prompt closes the open one in that chat; a note is cut at 500 characters and doesn't set `edited`;
  - with `telegram.notify_detail = "short"` the message says only that a note exists, never its text;
  - the Mini App shows the note field in the main part of the operation sheet, under the categories.
- Alternatives: "the next message is the note" — a forgotten prompt would turn `350 кафе` into a note; only a reply
  to the operation message, no button — needs no migration but is hard to discover; notes only in the Mini App.
- Consequences: a bot can delete messages in a private chat for 48 hours, so a reply to an older prompt saves the
  note and leaves the messages. A reply to any other message is still a typed expense.
- Related: R-034, R-019, D-022, D-018.

## D-033 The note is above the categories in the operation sheet
- Date: 2026-12-23 · Status: accepted · Author: owner (details — agent)
- Context: D-032 put the note under the 16 category pills, so on a phone it was below the fold.
- Decision: the note field goes between the amount and merchant fields and the categories. The rest of D-032 stands.
- Consequences: the categories start lower by one field.
- Related: D-032, R-035.

## D-034 Operations are encrypted with a key kept on the server
- Date: 2026-12-24 · Status: accepted · Author: owner (details — agent)
- Changes: D-002, only in how `raw_events` is stored.
- Context: several people use one server, and its owner works with the database as a DBA. They should not see other
  people's spending in a query, a dump or a backup.
- Decision:
  - `database.encrypt` (off by default) seals the amount, balance, merchant, card and note of an operation, the raw event,
    a user's own merchant rules and the text of a queued message: AES-256-GCM, a key per user derived with HKDF
    from `TRACKER_DATA_KEY`, one blob per row, padded so its length says little;
  - readable: whose row it is, time, bank, currency, category, direction, kind, status, category and device names;
  - sealed values are filtered and summed in Python for both kinds of rows, so there is one code path;
  - migration 007 adds the `enc` columns; `app.cli reseal` converts stored rows to the current setting, checks each one
    by reading it back, then rewrites the tables and their statistics. It is the only code that updates `raw_events`;
  - the services refuse to start when the key doesn't open the stored data;
  - the access log keeps no query strings: they hold search words.
- Alternatives: a key only the user has (end to end) — the server parses the pushes, so its admin could still
  capture new ones, while bot summaries, the merge and reparse would stop working and a lost password would
  lose the history; pgcrypto — the key would travel in SQL and could reach the Postgres log; disk encryption —
  doesn't hide anything from a query.
- Consequences: this stops a casual look and a leaked dump, not a deliberate one. Root can read the key, and whoever
  has the bot token can sign in as any user. A lost key loses the data, so its copy is kept off the server and apart
  from the backups. Dumps made before `reseal` stay readable, and old WAL files do until Postgres recycles them.
  There is no key rotation yet.
- Dependency: `cryptography`.
- Related: R-036, R-013, D-002, D-019.
