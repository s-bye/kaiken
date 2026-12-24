# Commands

Run everything from `api/`. Python 3.12+. No Docker (D-014): Postgres 18 (D-021) runs natively
(Windows — the EDB installer; Debian/Ubuntu — the PGDG apt repository).

## With Docker (D-031)

```bash
docker compose up                    # Postgres 18 + the API on http://127.0.0.1:8000, live reload
docker compose run --rm tests        # the whole suite, e2e included, on the test-db database
```

Without Docker:

## Setup

```bash
pip install -r requirements.txt
createdb -U postgres tracker
```

## Run locally

```bash
cp ../config.example.toml ../config.toml              # settings (D-019); secrets go to the environment
export DATABASE_URL=postgresql://postgres:<password>@localhost/tracker
export TG_TOKEN=<token> TRACKER_WEBHOOK_SECRET=<random>
uvicorn app.main:app --reload       # migrations are applied on startup
python -m app.worker                # bot worker (outbox → Telegram), a second terminal
```

The UI is a Telegram Mini App: it logs in with `initData`, so outside Telegram it only shows "open from Telegram".
Telegram needs HTTPS for the Mini App and the webhook, so the bot is checked on the VPS.

## Deploy to the VPS (R-001)

On Docker: `deploy/docker/README.md`. With systemd:


One-time, as root on the server: `deploy/bootstrap.sh` (packages, SSH keys only), `deploy/postgres-upgrade.sh`
(only for a server that came with Debian's Postgres 17). Then, for every update:

```bash
bash deploy/upload.sh <ssh-host>                                   # from the dev machine
sudo bash ~/tracker-src/deploy/install.sh <domain>                 # on the server
```

Secrets: `/etc/tracker/env` (0600, root). Settings: `/etc/tracker/config.toml` (0640, root:tracker).
Admin CLI: see `app/cli.py` (run through `systemd-run` with the service environment).

Encryption (D-034): copy `TRACKER_DATA_KEY` from `/etc/tracker/env` to a safe place off the server, back up the
database, set `encrypt = true` under `[database]`, stop `tracker` and `tracker-bot`, run `app.cli reseal`, start them.

## Tests

```bash
pip install -r requirements-dev.txt
pytest                                   # unit tests; e2e tests are skipped without a database
TEST_DATABASE_URL=postgresql://app_test@127.0.0.1:5432/test-db pytest   # + e2e on Postgres (password in ~/.pgpass)
```

`TEST_DATABASE_URL` must name a test database (`test` as a separate word: `test-db`): the suite drops and rebuilds its schema. Telegram is
never called (`telegram.call` is replaced with a recorder). With no Postgres on the dev machine the e2e tests run on
the VPS in a separate `test-db` database (role `app_test`, no rights on `tracker`; `deploy/test-db.sh`, D-023).

Logs: `journalctl -u tracker -u tracker-bot -f`.

CI (`.github/workflows/ci.yml`) runs the same lint and suite on every pull request; `main` takes changes only
through a pull request with a green `tests` check.

Unified cross-platform commands (`setup`, `db`, `test`, `run`, `lint`) — R-022.
