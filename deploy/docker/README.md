# Running on Docker

The whole tracker in one compose project (D-031): Postgres 18, the API, the bot worker and Caddy, which gets
the TLS certificate by itself. The other way, systemd with no Docker, is `deploy/install.sh` (D-014).

You need a server with Docker Engine and the compose plugin, a domain pointing at it with ports 80 and 443 open,
and a bot token from @BotFather.

## First start

```bash
git clone <repo> kaiken && cd kaiken/deploy/docker
cp .env.example .env && chmod 600 .env       # DOMAIN, TG_TOKEN, two random secrets: openssl rand -hex 24
cp ../../config.example.toml config.toml     # telegram.bot_username, telegram.allowed_user_ids
docker compose up -d --build                 # migrations run when the API starts
docker compose run --rm api python -m app.cli tg-setup    # webhook, menu button, commands
```

Check: `curl https://<domain>/healthz` → `{"ok":true}`. Then the phone: README, "Set up your own", step 5.

## Everyday

```bash
git pull && docker compose up -d --build      # update; the database volume stays
docker compose logs -f api worker             # logs
docker compose run --rm api python -m app.cli            # lists the admin commands (reparse, tg-info, …)
docker compose exec -T db pg_dump -U tracker -Fc tracker > tracker-$(date +%F).dump   # a backup: encrypt it and
                                                                                      # keep it off the server
```

A change to `.env` or `config.toml` needs `docker compose up -d` to take effect.

## Moving from the systemd setup

1. `sudo systemctl stop tracker tracker-bot`, then a dump of the old database:
   `sudo -u postgres pg_dump -Fc tracker > tracker.dump`.
2. Fill `.env` and `config.toml` as above (the old settings are in `/etc/tracker/config.toml`; `TG_TOKEN` and
   `TRACKER_WEBHOOK_SECRET` can be taken from `/etc/tracker/env`, the database password is new).
3. `docker compose up -d db`, then
   `docker compose exec -T db pg_restore -U tracker -d tracker --no-owner --clean --if-exists < tracker.dump`.
4. Free ports 80 and 443: `sudo systemctl disable --now caddy`. Then `docker compose up -d --build` and
   `docker compose run --rm api python -m app.cli tg-setup`.
5. When everything works: `sudo systemctl disable tracker tracker-bot`; the host Postgres can be stopped.
   To go back: `docker compose down`, `sudo systemctl enable --now caddy tracker tracker-bot`.
