# Changelog

<!--
RULES FOR AGENTS
- Format: Keep a Changelog (https://keepachangelog.com/en/1.1.0/), versions follow SemVer.
- Any change to code, DB schema, API contract or configs → an entry in [Unreleased] IN THE SAME commit.
- Sections: Added / Changed / Fixed / Removed / Security / Migrations. Don't write empty sections.
- One line = one change, from the user's or operator's point of view, not "edited file X".
  End the line with references `(R-NNN, D-NNN)` when there are any.
- DB migrations — always a separate line in "Migrations" with the file name and whether it is reversible.
- A change to the shortcut API contract — mark it **BREAKING** and reference the decision in decisions.md.
- Bumping `PARSER_VERSION` — in "Changed", marked "reparse required".
- Release: the owner says "release" → rename [Unreleased] to [X.Y.Z] - YYYY-MM-DD and add a new empty [Unreleased].
  Major — a breaking shortcut API change, minor — new features, patch — fixes.
- Don't edit released versions.
-->

## [Unreleased]

The first version of the project; the prototype is in progress and deployed on the VPS (R-001).

### Added
- `database.encrypt`: amounts, balances, merchants, cards, notes, raw events, a user's merchant rules and queued message
  texts are stored encrypted with `TRACKER_DATA_KEY`; `app.cli reseal` converts the stored rows, both ways. The app
  works the same; off by default (R-036, D-034).
- Notes from the bot chat: 📝 under an operation asks for a reply, and the reply becomes the note; a reply to the
  operation message works too, `-` clears it; both messages are then deleted and the operation message shows the
  note (only "has a note" with `notify_detail = "short"`) (R-034, D-032).
- Docker: a `Dockerfile`, `compose.yaml` for development (Postgres 18, live reload, tests in a container) and
  `deploy/docker/` for a server with Caddy and automatic TLS; CI checks both (D-031).
- CI on GitHub Actions: lint and all tests on Postgres 18 for every pull request; a pull request template (R-007).
- BTB (Bai-Tushum Bank) is recognised by the parser (R-003).
- Line icons for the 16 default categories in the Mini App (Lucide, ISC licence in `static/icons/LICENSE`), drawn in
  the category's colour; banks, income and own transfers get icons too. A user's own category and bot messages keep emoji.
- The shortcut API also at the short address `/api/v1/ping`, `/api/v1/events`; `/shortcut/v1` stays (D-020).
- `deploy/install.sh <domain> <old-domain>…`: Caddy serves extra names, for a domain move.
- One bank action, several pushes (D-028): a transfer between own accounts (an outgoing and an incoming transfer
  of the same amount in different banks within 120 s) is a pair — not spending, not income, one bot message
  "Simbank → O!Bank" with a "Not my own transfer" button; a push without an amount ("Билет оплачен") becomes
  the note of the payment next to it; the direction comes from the balance change when the bank writes none.
  Settings `parser.transfer_window_sec`, `parser.notice_window_sec` (R-003).
- Timing log for the bot: one line per webhook update (its kind, never the text) and per Telegram API call.
- Telegram bot: webhook `POST /tg/webhook` (secret header), `/start` with a Mini App button; `app.cli tg-setup`
  registers the webhook, menu button and commands (R-014, D-013).
- Bot messages about new operations with buttons ✅ Accept / 🏷 Category / ✏️ Edit (opens the Mini App) / ❌ Reject;
  sent by a separate worker (`python -m app.worker`, `tracker-bot.service`) from an `outbox` table after a 30 s delay
  so an Apple Pay event and its bank push give one message; edits and deletes in the Mini App update the message
  (R-019, D-018, D-022).
- Expenses typed to the bot in one line — `350 кафе`, `1 200 такси вчера`, `$20 Spotify`, `+50000 зарплата` — are
  saved as confirmed manual operations and answered with the usual message and buttons; a category name in the
  text (any UI language) sets the category, otherwise the merchant rules do; `/help` shows the format
  (rerun `tg-setup` to list it) (R-031).
- Quick summaries in the bot: `/today`, `/week`, `/month` — spent in KGS with the count, the change against the
  same stretch of the previous period, top categories, income, other currencies, operations waiting to be sorted;
  buttons under the summary switch the period in place (rerun `tg-setup` to list the commands) (R-032).
- Per-user choice of what the bot sends — expenses, income, transfers, cash withdrawals, unparsed — in «Ещё»;
  the default comes from `telegram.notify_default` (D-022).
- «Принять» marks an operation confirmed; the operations list has a «Неподтверждённые» filter (D-022).
- One config file `config.toml` (`config.example.toml` documents every key), `TRACKER_<SECTION>_<KEY>` overrides,
  secrets only from the environment, validated on startup (R-024, D-019).
- Test suite: unit tests and e2e tests on Postgres for the shortcut contract, Mini App auth, the bot and the outbox;
  `requirements-dev.txt` (pytest, httpx) (R-028).
- Shortcut API v1: `POST /shortcut/v1/events` and `GET /shortcut/v1/ping`; every response is JSON with `ok`,
  a resend with the same `event_id` is idempotent (R-023, D-020).
- Device tokens for the shortcuts: issued and rotated in «Ещё» → «Устройства», shown once; rotation keeps the data
  (R-023, D-020).
- `shortcuts/README.md` — step-by-step spec for building the shortcuts and automations on iPhone (R-023, D-001);
  § 0 — dump automations that collect real notification and Wallet texts without a server (R-003).
- `deploy/bootstrap.sh` — VPS bootstrap: python3-venv and Caddy from its official repository, SSH keys only
  (R-001, D-014).
- `deploy/postgres-upgrade.sh` — upgrades the server's Postgres 17 to 18 from PGDG after a full dump (R-001, D-021).
- `deploy/install.sh` + `upload.sh` — install or update the API on the VPS: user `tracker`, venv in `/opt/tracker`,
  `tracker.service` on 127.0.0.1:8000, Postgres role/DB with peer auth and D-014 tuning, `/etc/tracker/env` (0600),
  Caddy with TLS, a 64 KB body limit and HSTS for the given domain (R-001, D-009, D-014).
- Event ingestion core: an immutable `raw_events` journal, idempotency by `(device_id, event_id)`, parsing in the same
  DB transaction; a parser crash yields `unparsed` and the event is kept (D-002).
- Push parser: the bank from the text (MBANK, BakAi, Simbank, O!Bank, Kompanion, KICB, DemirBank, Eldik, Aiyl Bank,
  MegaPay, Optima), amount/currency/balance/card/merchant, operation kind; OTP and ads → `ignored`,
  unknown → `unparsed` (D-006).
- Apple Wallet transaction parser: amounts in any locale, merchant, card → bank.
- Merge of the Apple Pay event and the bank push about the same purchase (D-005).
- Categories from merchant rules + personal rules that recategorize past transactions (D-007).
- Reparse that keeps manual edits (D-002).
- Web UI (PWA): month overview, daily chart, categories, banks, top merchants; a searchable list; an "Inbox" for
  unparsed events; manual entries (cash); CSV export; devices.
- CLI: `create-user`, `set-password`, `reparse`.
- Docs: `AGENTS.md` as a short project map with the agent rules in `docs/harness/` (workflow, invariants, style,
  commands); `roadmap.md`, `decisions.md`, `changelog.md`, `README.md`; `.gitignore`; `.gitattributes` keeps LF line
  endings on every OS (R-022).
- Decisions: own shortcuts and API contract (D-001), Telegram Mini App (D-012), Telegram login with a whitelist (D-013),
  Hetzner without Docker (D-014), parsing rules in `rules/*.toml` (D-015), shortcut API v1 with a device token
  instead of pairing (D-020). Proposed: canonical schema v1 (D-016), Go as a possible port (D-017),
  asynchronous bot notifications (D-018), a single config file (D-019).

### Changed
- Mini App: the note is above the categories; closing a sheet with unsaved changes asks first; a tap or drag on the
  daily chart shows that day's total; line icons for devices and their buttons (R-035, D-033).
- The note field in the Mini App's operation sheet moved out of «Подробнее» to the main part, under the categories,
  and takes two lines (R-034).
- The bot reuses its HTTPS connection to Telegram: ~37 ms per Bot API call instead of ~95 ms;
  `telegram.keepalive_idle_sec` (default 120 s, 0 = off) closes a connection idle that long (D-030).
- Mini App: "Add a device" instead of "Add an iPhone".
- Mini App follows the canvas "Soft" screens (D-027): the overview has the month total on the ground, a chart card
  and KPI cards, categories with tinted icons; the list has the month as its title, a search pill, All / Unconfirmed;
  the island tabs and + share one row. The operation sheet: the amount as a header, amount and merchant fields,
  category pills, the rest under "More details", pill actions, the save pill always in view (no Telegram MainButton).
- Parser v3 — **reparse required**: MBANK purchases come with CRLF line breaks and lost their merchant —
  line breaks are normalized; an MBANK top-up takes the sender from "Отправитель:", not "Cash-in";
  O!Bank "… сом оплачено / Сервис: <person>" is a transfer, so a transfer to oneself from O!Bank pairs with
  the incoming side in another bank (R-003, D-028).
- One shortcut "Tracker" instead of "Tracker · Key" + "Tracker · Send": the first run by hand asks for the
  token (prefilled from the clipboard) and keeps it in `Shortcuts/token.txt`; a rejected token deletes
  the file. The Mini App setup steps follow (R-023).
- Parser v2 — **reparse required**: exact templates for Simbank (emoji title, the som sign with invisible marks,
  🤑 in, 💸 to a person a transfer, cashback is not income) and MBANK (`Перевод: 26 KGS` + the counterparty line);
  O!Bank incoming payments, salary and `Сервис:` merchants; the bank comes from the push's app name first;
  a push without an amount is `ignored`, not sent to the inbox (R-003).
- Code split by area: `app/web/` (the Mini App API: auth, settings, devices, categories, summary, transactions,
  export) and `app/bot/` (webhook, commands, typed expenses, buttons, summaries) instead of `web_api.py` and `bot.py`;
  the Mini App is native ES modules (`static/js/`, no build step) instead of one `app.js`.
- Static files are served with `Cache-Control: no-cache` (revalidated by ETag), so a deploy never leaves Telegram's
  WebView with a mix of old and new modules.
- Mini App and bot in Russian and English: words come from `static/i18n/<code>.json`, the language is picked in
  «Ещё», stored on the user and defaults to Telegram's; bot messages, buttons and answers follow it; a new language
  is one file and one line in `static/i18n/index.json` (R-030, D-024, D-025).
- Default categories and CSV headers in the user's language (R-030, D-026).
- Mini App in the "Soft" look in the Telegram theme's colours: double-bezel cards, a floating tab island, pill buttons
  and chips, a large headline amount, spring motion; the Geist font is served from `static/fonts/geist` with its OFL
  licence (R-030, D-027).
- Mini App polish after the design skill rules: buttons say what they do («Удалить операцию»), headings in sentence
  case, 16px text and nothing under 13px, 44px tap targets and 48px fields (no zoom on iOS), a visible focus ring,
  press feedback, reduced-motion support; outside Telegram the page is blank (R-030).
- **BREAKING** for `/api`: auth is `Authorization: tma <initData>` from Telegram with a whitelist
  (`telegram.allowed_user_ids`); the user is created on first login (R-016, D-013).
- The UI is a Telegram Mini App: Telegram theme colors, BackButton, MainButton «Сохранить», haptics, safe areas,
  dialogs instead of `prompt`/`confirm`; CSV through `WebApp.downloadFile` with a 5-minute signed link (R-015, D-012).
- Any operation can be deleted, not only manual ones; its raw event stays in `raw_events` (D-002, D-022).
- `app.cli`: `link-telegram <login> <telegram_id>`, `reparse <telegram_id>`, `tg-setup`, `tg-info`.

### Removed
- «Принять» in the bot, «Подтвердить операцию», the unconfirmed filter and the dot in the Mini App: an operation
  counts as soon as it arrives; Accept under older messages still answers (D-032).
- Login/password, cookie sessions, `/api/login`, `/api/logout`, `cli create-user` / `set-password` (D-013).

### Fixed
- Mini App: a month or tab that fails to load says so and offers a retry; before, the old month's total stayed under the
  new month's name. A slow answer no longer lands on another month or tab (R-035).
- Mini App: search keeps every letter typed while the answer is on its way; opening a category or bank from the overview
  clears the previous search; an empty search says "nothing found", not "no transactions this month" (R-035).
- Mini App: a failed delete, hide, setting or device action shows an error instead of nothing (R-035).
- Mini App: the month's list shows up to 1000 operations (was 300, silently) and says when it is cut (R-035).
- Mini App: typed values no longer look like placeholders, small grey text keeps 4.5:1 contrast, amounts read
  1 250,50, not 1 250,5; the keyboard and screen readers stay inside an open sheet, Escape closes it (R-035).
- The bot's greeting and the settings no longer offer to "accept" an operation (D-032).
- Two API processes starting on an empty database no longer fail on `schema_migrations`: the migration lock is
  taken before the table is created (found by the Docker CI job, D-031).
- The tab island changed width with the current tab's label; the current tab is one width now (128 px).
- An open sheet was hard to leave: a downward swipe minimized the whole Mini App. The sheet now has ✕, closes on a
  pull down, and Telegram's vertical swipe is off while it is open (Bot API 7.7).
- Form controls followed the phone's dark mode under a light Telegram theme (a black checkbox); they follow Telegram now.
- After Postgres closed idle connections, the next requests failed with 500 (`AdminShutdown`): the pool now
  checks a connection before handing it out and replaces a dead one.
- An Apple Pay purchase and its Simbank push were two operations: the push was `unparsed`, so it never merged
  with the Wallet event (R-003, D-005).
- A bot button could spin for 10 s: from the VPS, IPv6 connections to api.telegram.org sometimes hang for the whole
  timeout, and Python tries IPv6 first; Bot API calls now go over IPv4 only. The button press is answered before
  the message is redrawn.
- `app.cli` closes the DB pool on exit: no more `couldn't stop thread 'pool-1-worker-…'` warnings and 5-second waits (R-001).
- Migrations are read as UTF-8: on Windows the default locale encoding garbled the Cyrillic category names and
  merchant rules (R-023).

### Security
- The access log keeps no query strings: they held search words and export link signatures (R-036, D-034).
- Device token secrets are stored as sha256 (D-008).
- Mini App requests are signed by Telegram (`initData` HMAC, max age `telegram.init_data_max_age_sec`) and limited
  to the `telegram.allowed_user_ids` whitelist; the webhook checks `X-Telegram-Bot-Api-Secret-Token` (D-013).
- The production DB role `app` logs in with a password over 127.0.0.1; `CONNECT` on the DB is revoked from `PUBLIC`;
  tests run as `app_test` on `test-db` only (D-023).

### Migrations
- `007_encryption.sql`: `enc` columns for encrypted values, `raw_events.payload` may be null; changes no data; reversible
  once `reseal` has run with `encrypt = false` (D-034).
- `001_init.sql` — the initial schema + default categories and merchant rules. Irreversible (initial).
- `002_telegram.sql`: `users.telegram_user_id`, `users.notify`; `login` nullable; `password_hash` and `sessions`
  dropped; `transactions.confirmed_at`, `tg_chat_id`, `tg_message_id`; table `outbox`. Not reversible.
- `003_user_lang.sql`: `users.lang`. Reversible (drop the column) (R-030, D-025).
- `004_category_codes.sql`: `categories.code` for the 16 default categories, unique. Reversible (drop the
  column) (R-030, D-026).
- `005_transfer_pairs.sql`: `transactions.pair_id` + an index; reversible (drop the column) (D-028).
- `006_note_prompts.sql`: table `note_prompts` (the bot's open note prompts); reversible (drop the table) (D-032).
