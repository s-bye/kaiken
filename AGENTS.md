# AGENTS.md

Entry point for AI agents. Project language: English (code, comments, docs, commits); UI strings stay Russian/English.

**What it is.** A self-hosted expense tracker for Kyrgyz banks. iOS Shortcuts send bank push notifications and
Apple Wallet transactions to the API → Postgres (`raw_events` → parser → `transactions`) → a Telegram bot and
Mini App. Prototype, deployed on a VPS. The target architecture is reached only through `roadmap.md`.

## Before any task

1. `docs/harness/workflow.md` — how to work, permissions, definition of done.
2. `docs/harness/invariants.md` — rules that must never break.
3. `roadmap.md` — what to do; `decisions.md` — what not to change silently; `changelog.md` — what is done.
   `TODO.md` is a short view of the roadmap by kind of work, plus ideas; an **idea** there is not a task.

Also: `docs/harness/commands.md` (setup, run, tests), `docs/harness/style.md`, `README.md` (architecture).

## Hard rules

- **Never** commit secrets, `.env`, `config.toml`, bank dumps or real notification texts, names, card numbers,
  balances, Telegram ids, domains or server details. Fixtures are anonymized (invariant 9).
- **Never** push, deploy, touch the server, the database or bot tokens without a direct request in this task.
- **Never** edit an applied migration or released history; never weaken a test to make it pass.
- **Never** print or log tokens, message texts or URLs that carry the bot token.
- **Ask first**: a shortcut API change (`/shortcut/v1`, `/api/v1` only grow), a new migration, auth or security
  changes, a new dependency, deleting data, a decision's status, work outside the roadmap.
- **Keep** the ingestion path free of external network calls (invariant 7); money as `Decimal`/`numeric`, time as
  `timestamptz` with day boundaries in Asia/Bishkek; every DB or notification string through `esc()` in the UI.
- **Every change** comes with its tests and a `changelog.md` line; a non-obvious choice goes to `decisions.md`.
- Unclear task or a fork with different outcomes → one short question before writing code.

## Map

```
api/app/main.py          FastAPI app, static files, /healthz, migrations on startup
api/app/shortcut_api.py  /shortcut/v1/* and /api/v1/* — the contract the shortcuts call (invariant 1)
api/app/services.py      ingest, categorization, Wallet+push merge, reparse
api/app/vault.py         encryption of amounts, merchants, notes and raw events (D-034)
api/app/links.py         events of one action: own-account transfer pairs, notices, direction from balance
api/app/parser.py        push and Wallet parsing, pure functions
api/app/notify.py        outbox queue, bot message rendering, worker step (D-018, D-022)
api/app/worker.py        bot worker process (tracker-bot.service)
api/app/web/             /api/* for the Mini App: auth (initData), settings, devices, categories, summary,
                         transactions, export (CSV)
api/app/bot/             /tg/webhook: routing, commands, typed expenses, buttons, notes, summaries
api/app/telegram.py      Bot API client (stdlib, IPv4, keep-alive pool — D-030)
api/app/config.py        config.toml + env loader (D-019); db.py, cli.py — DB pool, admin commands
api/migrations/          NNN_*.sql, applied on startup (invariant 3)
api/static/              Telegram Mini App, no build step: index.html, app.js, js/*.js (ES modules), style.css,
                         i18n/<code>.json, fonts/, icons/
api/tests/               pytest: unit + e2e on Postgres (TEST_DATABASE_URL)
deploy/                  VPS scripts and systemd units; deploy/docker/ — the same on Docker (D-031)
Dockerfile compose.yaml  image (dev, runtime) and the development stack
config.example.toml      every setting with its default
shortcuts/README.md      build spec for the iOS Shortcuts
docs/harness/            agent rules
```
