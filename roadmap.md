# Roadmap

<!--
RULES FOR AGENTS
- Read this file before any task: take the top unblocked item in "Now" unless the owner named another one.
- Item = `### R-NNN Title` + fields. IDs are never reused or renumbered; a new ID = current max + 1.
- Statuses: `todo` → `doing` → `done` | `blocked` | `dropped`. Set `doing` when you start; `done` only when
  ALL acceptance criteria are met and the tests pass.
- A finished item: status `done`, the date, a link to the changelog entry; then move it to "Done" as one short line.
- If an architectural decision is made along the way, record it in decisions.md and reference D-NNN in "Decisions".
- New ideas and debts found along the way go to "Later" with status `todo` and `Source: agent, YYYY-MM-DD`.
- Don't change priorities or delete the owner's items without a request — only status `dropped` with a reason.
- `blocked` requires a "Blocker" field: what is needed from the owner.
- Priorities: P0 — the product doesn't work without it, P1 — important, P2 — improvement.
- Don't start items that rely on `proposed` decisions until the owner accepts them.
-->

Updated: 2026-12-24

Target architecture: own iOS Shortcuts (D-001) → API on a Hetzner VPS 4 GB, systemd, no Docker (D-014) → Postgres →
Telegram bot + Mini App with Telegram login and a whitelist (D-012, D-013); all settings in one config (D-019).
Current code: shortcut API v1, ingestion core, parser, the Telegram bot and Mini App; deployed on the VPS.

## Now

### R-022 Harness for AI agents
- Status: doing · P0 · Source: owner, 2026-11-13
- What: infrastructure that makes agents work predictably and verifiably; built step by step, before other tasks.
- Steps:
  - [x] `AGENTS.md` — a short entry point and project map; rules in `docs/harness/`; `CLAUDE.md` → `@AGENTS.md`;
  - [x] git repository (initialized by the owner) + `.gitignore`;
  - [ ] unified commands: `setup`, `db`, `test`, `run`, `lint` — cross-platform (development on Windows without
        Docker, make or just — D-014);
  - [ ] linter/formatter (ruff) + pre-commit, secret scanning;
  - [ ] fixtures layout `tests/fixtures/` + anonymization rules;
  - [ ] a test for each invariant in `docs/harness/invariants.md` (together with R-028);
  - [x] CI (R-007);
  - [ ] Claude Code hooks (`.claude/settings.json`): tests after edits, block edits to applied migrations and `.env`;
  - [x] PR template (`.github/pull_request_template.md`).
- Acceptance: a new agent with no context sets up the environment, runs the tests and knows what is forbidden from
  `AGENTS.md` and `docs/harness/` alone; violations of invariants 1–3 are caught automatically (a test or a hook),
  not only by text.

### R-024 Single config for all settings
- Status: doing · P1 · Source: owner, 2026-11-14
- What: `config.toml` + `config.example.toml` per D-019 — server, DB, Telegram bot (whitelist `allowed_user_ids`),
  parser, shortcut; secrets only from the environment; validation on startup. Goal: easy setup once the project
  goes open source. Do it before R-014 so the bot settings go into the config from the start.
- Acceptance:
  - configurable values (URL, TZ, TTLs, windows, limits) are not hardcoded — they come from the config, with defaults
    documented in `config.example.toml`;
  - without `config.toml` the service starts on defaults + env (for tests); a broken config → a clear error,
    the service doesn't start;
  - loader tests: defaults, env override, validation error, a secret in the toml → error;
  - `config.toml` is in `.gitignore`; setup is described in README and `docs/harness/commands.md`.
- Decisions: D-019 (accepted 2026-11-23).

### R-001 Deploy to Hetzner without Docker
- Status: doing · P0
- Progress (2026-11-23): `deploy/bootstrap.sh` and `deploy/postgres-upgrade.sh` run by the owner; Postgres 18
  (PGDG) on localhost, Caddy with TLS, `deploy/install.sh` deployed the API: `/healthz` answers from outside,
  HTTP → HTTPS, HSTS on, the API and Postgres listen on localhost only, SSH by key only.
  Left: a reboot check, backups, the cloud firewall.
- Also in acceptance: a temporary NOPASSWD sudo rule for the deploy, if one is added, is removed at the end.
- What: a Hetzner Cloud VPS 4 GB, services from OS packages under systemd (D-014): Postgres 18 (PGDG, D-021),
  Caddy (apt) with TLS, the API in a venv; a domain; backups by cron or a systemd timer.
- Acceptance:
  - the OS and architecture are chosen (x86 CX / ARM CAX);
  - Hetzner Cloud Firewall: 22 (own IP if possible), 80, 443; Postgres listens on localhost only;
  - Postgres tuned for 4 GB (D-014): `shared_buffers=1GB`, `effective_cache_size=2.5GB`, `work_mem=16MB`,
    `max_connections=30`;
  - `deploy/` in the repo: systemd unit(s), Caddyfile, install/update script, backup script;
  - the API comes back after a VPS reboot (unit `enabled`), logs in journald; secrets in an `EnvironmentFile`
    with mode 0600;
  - `https://<domain>/healthz` → `{"ok":true}`;
  - a manual backup run produces an encrypted dump that is copied off the VPS (Storage Box).
- Decisions: D-014, D-021, D-009.

### R-014 Telegram bot and webhook
- Status: doing · P0
- What: a bot via BotFather, `POST /tg/webhook` checking `X-Telegram-Bot-Api-Secret-Token`; `/start` opens the Mini App.
  No device pairing: devices use tokens issued in the UI (D-020); the bot may issue them later.
- Acceptance: a webhook call with a wrong secret → 403, a valid one is processed; `/start` replies with a Mini App
  button; an e2e webhook test. Bot settings come from the config, the token and webhook secret from the environment (D-019).
- Decisions: D-013, D-019 (proposed).
- Depends on: R-001, R-024.

### R-016 Auth via initData + whitelist
- Status: doing · P0
- What: `Authorization: tma <initData>` on every `/api/*`, HMAC and `auth_date` checks; the user is created from the
  Telegram profile on first login, only if their id is in the whitelist `telegram.allowed_user_ids` (config, R-024);
  a migration `users` → `telegram_user_id`; login/password/sessions removed.
- Acceptance: tests for valid / expired / forged initData and for a user outside the whitelist;
  the changelog marks it **BREAKING** for `/api`.
- Decisions: D-013, D-019 (proposed).
- Depends on: R-024.

### R-015 Frontend as a Telegram Mini App
- Status: doing · P0
- What: adapt `static/`: `telegram-web-app.js`, `themeParams` → CSS variables, `BackButton` instead of closing
  the sheet, `MainButton` "Save", `HapticFeedback`, `contentSafeAreaInset`; CSV via `WebApp.downloadFile`
  or `sendDocument` from the bot.
- Acceptance: opens from the bot on iOS, follows Telegram's light/dark theme, every current screen works.
- Decisions: D-012.
- Depends on: R-014, R-016.

### R-017 Canonical transaction schema v1
- Status: todo · P0
- What: a migration — `rule_id`, `rules_version`; `kind` += `declined`; `bank` → codes from a closed list;
  freeze parsed records (reparse by default only `unparsed` and `heuristic`, a full one — with a diff).
- Acceptance: the migration and its reversibility are described in the changelog; `declined` is not counted in
  "Spent"; a test "the rule changed — a frozen record stayed the same".
- Decisions: D-016 (proposed — waiting for the owner).

### R-003 Parsing rules in rules/*.toml from real KG bank pushes
- Status: doing · P0
- Progress: the first dump arrived (2026-11-24): Simbank and MBANK templates in `parser.py`, O!Bank keywords,
  fixtures in `tests/test_parser_unit.py` (parser v2); events of one action are linked (`links.py`, D-028). Left: move to `rules/*.toml`, the formats not seen yet
  (declined, refund, withdrawal, fee, FX), other banks.
- What: move keywords and regexes from `parser.py` to `rules/banks.toml` (templates + heuristics, D-015);
  write `[[template]]` entries with examples from real notifications.
- Acceptance:
  - `parser.py` has no bank-specific strings — only the engine;
  - every template has ≥ 1 `example` with `expect`; the examples run in pytest and on service startup;
  - regexes are RE2-compatible (no lookbehind);
  - covered types: purchase, service payment, transfer out / in / by phone number, top-up, withdrawal, refund, fee,
    **declined**, FX operation, OTP/ads (noise) — for every bank the owner uses;
  - `unparsed` share over 7 days < 5% of events with an amount; false `parsed` on fixtures — 0.
- Decisions: D-015, D-016.
- Blocker: the owner sends notifications — the exact title/subtitle/body text, anonymized but keeping the format
  (digit count, spaces/NBSP, commas, dots). Collecting without a server: the dump automations,
  `shortcuts/README.md` § 0 → `Shortcuts/bank_dump.txt`.

### R-023 Own iOS Shortcuts and API contract
- Status: doing · P0 · Source: owner, 2026-11-14
- What: design the shortcut API contract, implement it on the server (the endpoints call `services.ingest`),
  write a step-by-step spec for building the shortcuts in the Shortcuts app on iPhone (`shortcuts/README.md`). D-001.
- Steps:
  - [x] contract — D-020 (accepted 2026-11-14): device token issued in the UI, `/shortcut/v1/events`, `/shortcut/v1/ping`;
  - [x] server: the endpoints; token issue/rotation in `/api/devices` and the UI; code-based pairing removed;
  - [x] build spec `shortcuts/README.md`;
  - [x] the owner builds the dump automations (spec § 0, iOS 27.2): Notification gives Title/Subtitle/Body/App,
        Wallet gives Amount/Merchant/Card or Pass/Name — spec corrected (2026-11-23);
  - [x] "Tracker · Ping" over LTE → the server returns `ok: true` (2026-11-23);
  - [ ] the owner builds the shortcuts and checks them on the phone — only via the VPS (R-001): transactions
        don't happen on the dev PC's Wi-Fi (owner, 2026-11-23);
  - [ ] e2e tests (together with R-028).
- Acceptance:
  - the contract is described in README and fixed by a decision; e2e tests for every scenario: token issue,
    ping, push / Wallet event, a resend with the same `event_id`, a wrong or rotated token, an invalid body;
  - both automations (bank notifications, Wallet) are built by the owner from the spec and send events to the server;
  - no registration run on the phone — nothing is lost on the first run;
  - a resend with the same `event_id` doesn't create a second transaction (identical notifications from different
    runs — R-018);
  - the bank comes from the source app if the trigger allows it (verify on the device), otherwise from the text (D-006);
  - no third-party shortcut files, texts, names or icons in the repo.
- Decisions: D-001, D-020.
- Depends on: the on-device check — R-001; tests — R-028.

### R-028 Test suite for the prototype
- Status: doing · P1 · Source: owner, 2026-11-14
- Progress: tests (unit + e2e on `test-db`): config, initData, the shortcut contract, `/api/*`, the bot and its
  outbox, i18n, typed expenses, summaries. Left: parser unit tests on anonymized fixtures (with R-003), a test per
  invariant (R-022), a way to run e2e on the dev machine (no Postgres there, D-014).
- What: the earlier tests were removed together with the old shortcut API; rebuild the suite on anonymized fixtures:
  parser unit tests (later — the `rules/*.toml` examples, R-003), e2e for the shortcut contract (R-023) and `/api/*`
  on Postgres, a test for each testable invariant.
- Acceptance: `pytest` passes locally on a native Postgres; test commands are in `docs/harness/commands.md`;
  `TEST_DATABASE_URL` points only to a test DB (e2e recreates the schema).
- Depends on: R-023 (contract e2e).

### R-031 Expenses typed to the bot
- Status: doing · P1 · Source: owner, 2026-11-23
- What: cash and other spending that has no push or Apple Pay event, typed to the bot in one line: amount, optional
  currency, text, optional date (`350 кафе`, `1 200 такси вчера`, `$20 Spotify`, `+50000 зарплата`, `… 21.11`).
  A word from a category name (RU or EN) sets the category; the rest is the merchant, categorized by merchant rules.
  The row is `source = 'manual'`, already confirmed; the reply is the usual operation message with its buttons.
- Acceptance: parser unit tests (amount formats, NBSP, `к`, currencies, dates, no amount → help); e2e: a typed
  expense is saved and answered, buttons work on it, merchant rules apply, strangers are refused, `/help` follows the
  user's language.
- Progress: deployed 2026-11-24, `tg-setup` rerun; left: the owner's check in Telegram.

### R-032 Quick summaries in the bot
- Status: doing · P1 · Source: owner, 2026-11-23
- What: `/today`, `/week` (from Monday), `/month` (from the 1st), in `tz_display`: spent in KGS and the count, the same
  stretch of the previous period with the change in %, the top 5 categories and the rest, income, other currencies
  (no conversion, R-010), the number waiting to be sorted; buttons switch the period by editing the message.
- Acceptance: unit tests for the periods (Monday, the January turn, a shorter previous month); e2e: totals skip
  unparsed, duplicates and transfers, the button edits the summary, strangers are refused.
- Progress: 149 tests pass on `test-db`; deployed 2026-11-24, `tg-setup` rerun; left: the owner's check in Telegram.

### R-034 Notes from the chat, no Accept
- Status: doing · P1 · Source: owner, 2026-11-27
- What: the bot's 📝 button asks for a reply that becomes the operation's note, then the reply and the prompt are
  deleted; Accept goes from the bot and the Mini App; the note field moves out of «Подробнее» (D-032).
- Acceptance: e2e — the prompt, a reply saves the note and deletes both messages, a reply to the operation
  message, `-` clears, a second prompt closes the first, a stranger is refused, a reply to another message is a
  typed expense; the short detail level hides the text; the owner checks it in Telegram.
- Progress: done on a branch, all tests pass on `test-db`; left: merge, deploy, the owner's check.
- Decisions: D-032.

### R-035 Mini App: honest states and accessibility
- Status: doing · P1 · Source: a UI review the owner asked for, 2026-12-23
- What: fix what the review found: stale or misplaced data after a failed or slow request, lost search letters, silent
  errors, the silent 300-row cut, unsaved changes lost, contrast, keyboard use; the note above the categories.
- Acceptance: with a failed or slow request the screen never shows another month's or tab's data; every failed action
  says so; all tests pass; the owner checks it in Telegram.
- Progress: done on a branch, checked in a local browser with mock data; left: merge, deploy, the owner's check.
- Decisions: D-033.

### R-036 Encrypted operations in the database
- Status: doing · P1 · Source: owner, 2026-12-24
- What: a setting that encrypts what an operation says, so the server's owner doesn't see other users' spending in
  the database, dumps and backups (D-034).
- Acceptance: e2e — one scenario gives the same Mini App and bot answers with and without encryption, and no table shows
  its texts; `reseal` converts the rows both ways without a change; a wrong key stops the start; on the server the
  old rows are encrypted after a backup, and the key has a copy off the server.
- Progress: the code is on a branch, all tests pass on `test-db`; left: merge, deploy, `reseal`, old plain
  dumps.
- Decisions: D-034.

## Next

### R-019 Bot notifications
- Status: doing · P1
- What: a message per expense / a daily digest; an unrecognized push comes with inline category buttons (replaces
  the "Inbox" tab); sent asynchronously through an outbox table after commit; a detail setting (bot messages are not
  end-to-end encrypted).
- Decisions: D-018 (accepted 2026-11-23), D-022.
- Owner, 2026-11-23: buttons accept / category / edit / reject; which kinds are sent is a per-user setting.
- Depends on: R-014.

### R-018 Content-based idempotency
- Status: todo · P1 · Source: agent, 2026-11-13
- What: a trigger that fires twice produces two events with different `event_id` → two transactions; the merge only
  catches wallet+push pairs. Add a dedup key `hash(source, title, body | amount+merchant, minute)`.
- Acceptance: a test — two identical pushes with different event_id → one transaction.
- Related: R-023 — our shortcut can send a content-based key itself; the server-side check is needed anyway.

### R-008 Monitoring and availability alerts
- Status: todo · P1 (raised from P2)
- What: `/metrics` (events/min, unparsed share, parser errors, latency); alerts when `/healthz` is down and when there
  are no events for N hours. If the API/DB is down, events from the phone are lost unless the shortcut retries (R-023).
  Reuse the owner's Prometheus/Grafana; a Grafana datasource on Postgres.

### R-004 Internal transfers between own accounts
- Status: todo · P1
- What: a transfer "MBANK → BakAi" gives `out` in one bank and `in` in the other — it inflates transfers and income.
  Pair `out/transfer` + `in` with the same amount within N minutes, mark them internal, exclude from totals.
- Acceptance: a test on a pair of events; monthly totals ignore the internal transfer; it shows as one line in the list.

### R-005 Category rules management in the Mini App
- Status: todo · P1
- What: a list of the user's `merchant_rules`, delete/edit; today rules are only created by the checkbox in
  a transaction card.
- Depends on: R-015.

### R-006 Budgets and limits per category
- Status: todo · P1
- What: a monthly limit per category, progress in "Overview", a bot notification at 80% / 100%.

### R-007 CI
- Status: doing · P1
- Progress: a `docker` job checks the compose files, the image and runs the suite in the dev container (D-031).
- Progress: `.github/workflows/ci.yml` — ruff and the whole suite on a postgres:18 service on every pull request
  and push to main; a PR template with the definition of done. Left: the owner makes the check required on `main`.
- What: `pytest` with a postgres:18 service (including the `rules/*.toml` examples); no Docker image build (D-014).
- Depends on: R-028.

## Later

### R-009 Subscriptions and recurring payments
- Status: todo · P2 — detect recurring payments (same merchant, ~same amount, ~30-day period).

### R-010 Multi-currency
- Status: todo · P2 — convert USD/EUR/RUB/KZT to KGS at the NBKR rate on the operation date; totals are per currency for now.
- Plan (discussed 2026-11-23, postponed by the owner): rates from `nbkr.kg/XML/daily.xml` (USD, EUR, CNY, KZT, RUB;
  windows-1251, comma decimals, `Nominal`, the date the rate takes effect) and `weekly.xml` (the rest, valid 7 days),
  fetched by the bot worker into `fx_rates`; `transactions` gets `amount_kgs`, `fx_rate`, `fx_day`, `fx_source`
  (`nbkr` | `bank` | `manual`); the rate of the operation's local date, else the latest earlier one, recomputed when the
  exact rate arrives or the row is edited; no rate → "no rate", never zero. Ingestion stays offline (invariant 7).
  UI: the month total in KGS includes every currency, rows show "≈ N с"; the bot and CSV show the KGS amount.
  A debited KGS amount from the bank push wins over NBKR once R-003 parses it. Open: totals include all currencies
  (proposed yes); a manual rate in the card (proposed later). Decision to write: D-029.

### R-011 Shared rate limit
- Status: todo · P2 — in-memory per worker today (D-010); move to Postgres or Caddy.

### R-012 Telegram bot
- Status: dropped — absorbed by R-014 (the bot became a required part of the architecture, D-012).

### R-013 Encrypted backups
- Status: todo · P2 — `pg_dump | age/gpg`, stored off the VPS (Hetzner Storage Box).

### R-021 Backend port to Go
- Status: todo · P2
- What: `net/http` + `pgx` + `sqlc`; the HTTP contract tests (R-028) run against the binary; the DB schema and
  `rules/*.toml` stay the same.
- Decisions: D-017 (proposed).
- Depends on: R-003, R-017.

### R-025 Unlinking a device deletes its transactions and raw_events
- Status: todo · P1 · Source: agent, 2026-11-14
- What: `DELETE /api/devices/{id}` deletes the `devices` row; the cascade `raw_events.device_id … on delete cascade`
  → `transactions.raw_event_id … on delete cascade` wipes all of the device's events and transactions.
  Breaks invariant 2 (D-002).
- Acceptance: an e2e test "unlinked — transactions and raw_events are still there"; unlinking doesn't delete the device
  row (or the FK becomes `restrict`) — needs a new migration, only with the owner's approval.

### R-030 Mini App: Russian and English, polish by the design skill rules
- Status: doing · P1 · Source: owner, 2026-11-23
- What: languages from per-language dictionaries (D-024); the parts of the `design-taste-frontend` skill that fit an
  app UI (copy rules, 44px targets, 48px fields, nothing under 13px, sentence case, focus ring, press and hover
  motion, reduced motion); a blank page outside Telegram.
- Acceptance: every UI word comes from `static/i18n`; switching the language re-renders the app; copy-lint has no
  FAIL or WARN on the English strings; screenshots at 390px (light and dark) show no clipped or overlapping text;
  checked by the owner in Telegram after a deploy.
- Progress: bot messages follow the user's language too (D-025, migration 003). 91 tests pass on `test-db`;
  deployed 2026-11-23, `tg-setup` rerun; left: the owner's check in Telegram.
- Progress: the owner picked the "Soft" look on the design canvas (D-027); ported to `static/` with Geist served
  locally; screenshots at 390px light/dark checked; deployed 2026-11-23 (96 tests pass on `test-db`).

### R-026 The default month uses server time, not Asia/Bishkek
- Status: todo · P2 · Source: agent, 2026-11-14
- What: `month_range` in `web/summary.py` uses `datetime.now()` (UTC on a server) → from 00:00 to 06:00 on the 1st
  the previous month opens by default. Breaks invariant 6.
- Acceptance: a test with frozen time at the month boundary.

### R-027 Reparse reverts manual triage when only status/category changed
- Status: todo · P2 · Source: agent, 2026-11-14
- What: `PATCH /api/transactions/{id}` with only `status` (and/or `category_id`) doesn't set `edited`; the next reparse
  turns the row back into `unparsed`. Breaks invariant 4. The UI usually sends `direction`/`kind` too, so it's rare.
- Acceptance: an e2e test "moved unparsed → parsed, reparsed — the status stayed".

## Done

- R-000 MVP: ingestion core, parser, Apple Pay + push merge, web UI — 2026-11-13.
