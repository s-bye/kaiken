# TODO

A quick view of what is planned and what would be nice to have, grouped by kind of work.
[`roadmap.md`](roadmap.md) stays the source of truth: the details, acceptance criteria and statuses live there;
an item here with an `R-NNN` is one line from it. Items marked **idea** are not planned yet; one becomes work only
after it gets a roadmap item. Keep it in step with the roadmap: a new item gets a line here under its kind, a done or
dropped one loses its line.

Priorities as in the roadmap: **P0** the product doesn't work without it, **P1** important, **P2** improvement.

Updated: 2026-12-23

## Bugfixes

Known bugs, each breaking an invariant (`docs/harness/invariants.md`).

- [ ] **R-025** · P1 · Unlinking a device deletes all its `raw_events` and transactions through `on delete cascade`
      (invariant 2). Needs a migration, so it waits for the owner's OK.
- [ ] **R-026** · P2 · The default month in the Mini App uses server time (UTC): from 00:00 to 06:00 on the 1st
      it opens the previous month (invariant 6).
- [ ] **R-027** · P2 · Changing only the status or category doesn't mark the row `edited`, so the next reparse can
      undo the manual triage (invariant 4).
- [ ] **R-018** · P1 · A trigger that fires twice sends two events with different `event_id` and gives two
      transactions; dedup by content (source, text or amount + merchant, minute).

## Enhancements

### Parsing and data

- [ ] **R-003** · P0 · Move the bank rules from `parser.py` to `rules/*.toml` with examples run as tests; the formats
      not seen yet: declined, refund, withdrawal, fee, FX; exact templates for more banks.
- [ ] **R-017** · P0 · Transaction schema v1: `rule_id`, `rules_version`, kind `declined`, bank codes from a closed
      list, parsed records frozen on reparse. Waits for D-016.
- [ ] **R-010** · P2 · Multi-currency: amounts in KGS at the NBKR rate of the operation date (the plan is in the
      roadmap).
- [ ] **R-009** · P2 · Detect subscriptions and recurring payments.
- [ ] **idea** · Merchant names cleaned up: `GLOVO*1234 BISHKEK` and `Glovo` become one merchant, so the rules and
      totals see them together.
- [ ] **idea** · Balances by account: the last balance from each bank's push, on one screen.

### Mini App

- [ ] **R-035** · P1 · Fixes from the UI review (failed and slow loads, search, errors, contrast, keyboard); left:
      merge, deploy and the owner's check.
- [ ] **R-005** · P1 · Manage category rules: list, edit, delete (today they are only created from a transaction).
- [ ] **R-006** · P1 · Monthly limits per category, progress in the overview, a bot message at 80% and 100%.
- [ ] **R-030** · P1 · Finish the Russian/English polish and the owner's check in Telegram.
- [ ] **idea** · Filters in the list: by bank, card, amount range, kind.
- [ ] **idea** · Split one operation across several categories (a supermarket bill with home goods in it).

### Bot

- [ ] **R-034** · P1 · 📝 Note instead of Accept: the note comes as a reply in the chat; left: merge, deploy and
      the owner's check.
- [ ] **R-019** · P1 · Per-user choice of which operations get a message; a daily digest.
- [ ] **R-031**, **R-032** · P1 · Typed expenses and `/today` `/week` `/month` are deployed; left: the owner's check.
- [ ] **idea** · A weekly digest on Monday morning, with the week's top categories against the previous week.

## Optimization

Nothing is slow today: a push is parsed in tens of microseconds, and Bot API calls reuse their connection (D-030).
These are for when the load grows.

- [ ] **idea** · The bot worker polls the outbox every `worker_poll_sec`; `LISTEN/NOTIFY` would send messages at
      once and keep the worker idle between events.
- [ ] **idea** · Indexes by what the queries really use: `transactions (status)` alone is weak, a partial index for
      unparsed rows per user would serve the inbox better. Check with `EXPLAIN` on real volumes first.
- [ ] **R-021** · P2 · Backend port to Go (D-017, proposed); the HTTP contract tests run against the binary.

## Reliability and operations

- [ ] **R-001** · P0 · The VPS: a reboot check, the cloud firewall, backups.
- [ ] **R-013** · P2 · Encrypted backups (`pg_dump | age`), copied off the server; **idea**: a restore drill on a
      schedule, so a backup is known to work.
- [ ] **R-008** · P1 · Monitoring: `/metrics` (events per minute, unparsed share, errors, latency), alerts when
      `/healthz` is down or no events came for N hours.
- [ ] **R-011** · P2 · The rate limit is per process (D-010); move it to Postgres or Caddy.
- [ ] **idea** · The shortcut retries an event when the server is down, so nothing is lost during an update.

## Developer experience

- [ ] **R-022** · P0 · Harness: unified commands (`setup`, `db`, `test`, `run`, `lint`), ruff + pre-commit and secret
      scanning, `tests/fixtures/` with anonymization rules, a test per invariant, Claude Code hooks.
- [ ] **R-028** · P1 · Tests: parser fixtures with R-003, a test for each invariant.
- [ ] **R-007** · P1 · CI: make the `docker` check required on `main` too.
- [ ] **idea** · Dependabot for pip, GitHub Actions and the Docker base image.
- [ ] **idea** · Publish the runtime image to GHCR on a tag, so a server pulls it instead of building.

## Security

- [ ] **R-036** · P1 · Operations encrypted in the database (D-034): left are the merge, `reseal` on the server and the
      old plain dumps; **idea**: rotation of the data key.
- [ ] **R-016** · P0 · Auth via `initData` and the whitelist: left are the last acceptance items in the roadmap.
- [ ] **idea** · Secret scanning in CI (gitleaks or the GitHub built-in one) on every pull request.
- [ ] **idea** · An audit log of device token issue, rotation and removal, visible in Settings.
