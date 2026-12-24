#!/usr/bin/env bash
# Install or update the tracker API on the VPS (R-001, D-014, D-021). Debian 13, after bootstrap.sh and
# postgres-upgrade.sh. Upload the code first with deploy/upload.sh, then:
#
#   sudo bash ~/tracker-src/deploy/install.sh               # API only, reachable on 127.0.0.1:8000
#   sudo bash ~/tracker-src/deploy/install.sh <domain>      # + Caddy with TLS for <domain>
#   sudo bash ~/tracker-src/deploy/install.sh <domain> <old-domain> …   # extra names served too (a domain move)
#
# Idempotent: rerun to update the code. Values in /etc/tracker/env and /etc/tracker/config.toml are never
# overwritten; new keys are appended to env. A config.toml next to api/ (not in the repo) seeds the first install.
set -euo pipefail

[[ $EUID -eq 0 ]] || { echo "run as root: sudo bash $0 [domain]" >&2; exit 1; }

SRC=$(cd "$(dirname "$0")/.." && pwd)
DOMAIN=${1:-}
ALIASES=("${@:2}")
APP=/opt/tracker
PG_CONF_DIR=/etc/postgresql/18/main/conf.d
log() { printf '\n== %s\n' "$*"; }
die() { echo "$*" >&2; exit 1; }

[[ -f "$SRC/api/requirements.txt" && -f "$SRC/deploy/tracker.service" ]] || die "no api/ or deploy/ next to $0"
for d in "$DOMAIN" "${ALIASES[@]}"; do
  if [[ -n "$d" && ! "$d" =~ ^[a-z0-9]([a-z0-9.-]*[a-z0-9])?\.[a-z]{2,}$ ]]; then
    die "not a domain name: $d"
  fi
done

log "system user tracker"
id tracker >/dev/null 2>&1 || useradd --system --home-dir "$APP" --no-create-home --shell /usr/sbin/nologin tracker
install -d -o root -g root -m 0755 "$APP"

log "Postgres: tuning (D-014)"
install -d "$PG_CONF_DIR"
if ! cmp -s "$SRC/deploy/postgresql-tracker.conf" "$PG_CONF_DIR/tracker.conf"; then
  install -m 0644 "$SRC/deploy/postgresql-tracker.conf" "$PG_CONF_DIR/tracker.conf"
  systemctl restart postgresql@18-main
fi
sudo -u postgres psql -X -Atc "select name || ' = ' || current_setting(name) from pg_settings
  where name in ('shared_buffers', 'effective_cache_size', 'work_mem', 'max_connections', 'listen_addresses')"

log "secrets: /etc/tracker/env (D-019: secrets only in the environment)"
install -d -o root -g tracker -m 0750 /etc/tracker
[[ -f /etc/tracker/env ]] || (umask 077; echo "# Tracker secrets (R-001); settings are in config.toml" > /etc/tracker/env)
chmod 0600 /etc/tracker/env
# keys added by later versions are appended; existing values are never overwritten
add_env() { grep -q "^$1=" /etc/tracker/env || echo "$1=$2" >> /etc/tracker/env; }
set_env() { grep -v "^$1=" /etc/tracker/env > /etc/tracker/env.new || true; echo "$1=$2" >> /etc/tracker/env.new
            chmod 0600 /etc/tracker/env.new; mv /etc/tracker/env.new /etc/tracker/env; }
newsecret() { python3 -c 'import secrets; print(secrets.token_hex(32))'; }
add_env TRACKER_CONFIG /etc/tracker/config.toml
add_env TRACKER_WEBHOOK_SECRET "$(newsecret)"
add_env TG_TOKEN ""
add_env TRACKER_DATA_KEY "$(newsecret)"   # used when database.encrypt is on (D-034); losing it loses the data

log "Postgres: role app owns database tracker (password over localhost, D-023)"
role_exists() { sudo -u postgres psql -X -Atc "select 1 from pg_roles where rolname = '$1'" | grep -q 1; }
if ! role_exists app && role_exists tracker; then
  sudo -u postgres psql -X -q -c 'alter role tracker rename to app'   # keeps the ownership of the DB and its tables
fi
if ! grep -q '^DATABASE_URL=postgresql://app:' /etc/tracker/env; then
  pw=$(newsecret)
  sudo -u postgres psql -X -q -v ON_ERROR_STOP=1 -v pw="$pw" <<'SQL'
select 'create role app login' where not exists (select from pg_roles where rolname = 'app') \gexec
select format('alter role app login nosuperuser nocreatedb nocreaterole password %L', :'pw') \gexec
SQL
  set_env DATABASE_URL "postgresql://app:$pw@127.0.0.1:5432/tracker"
fi
sudo -u postgres psql -X -q -v ON_ERROR_STOP=1 <<'SQL'
select 'create database tracker owner app' where not exists (select from pg_database where datname = 'tracker') \gexec
revoke connect, temporary on database tracker from public;
SQL

log "settings: /etc/tracker/config.toml"
if [[ ! -f /etc/tracker/config.toml && -f "$SRC/config.toml" ]]; then
  install -m 0640 "$SRC/config.toml" /etc/tracker/config.toml    # prepared by hand, not in the repo
elif [[ ! -f /etc/tracker/config.toml ]]; then
  url=${DOMAIN:+https://$DOMAIN}
  sed "s|^public_url = \"http://localhost:8000\"|public_url = \"${url:-http://localhost:8000}\"|" \
    "$SRC/config.example.toml" > /etc/tracker/config.toml
fi
chown root:tracker /etc/tracker/config.toml
chmod 0640 /etc/tracker/config.toml

log "code and venv: $APP"
rm -rf "$APP/api.new"
cp -r "$SRC/api" "$APP/api.new"
find "$APP/api.new" -name __pycache__ -prune -exec rm -rf {} +
rm -rf "$APP/api.new/tests" "$APP/api.new/pytest.ini"
chown -R root:root "$APP/api.new"
chmod -R u=rwX,go=rX "$APP/api.new"
[[ -x "$APP/venv/bin/python" ]] || python3 -m venv "$APP/venv"
"$APP/venv/bin/pip" install -q --disable-pip-version-check -r "$APP/api.new/requirements.txt"
rm -rf "$APP/api.old"
[[ -d "$APP/api" ]] && mv "$APP/api" "$APP/api.old"
mv "$APP/api.new" "$APP/api"
"$APP/venv/bin/python" -m compileall -q "$APP/api/app"

log "systemd: tracker.service"
install -m 0644 "$SRC/deploy/tracker.service" /etc/systemd/system/tracker.service
systemctl daemon-reload
systemctl enable -q tracker
systemctl restart tracker
for _ in $(seq 30); do
  curl -fsS http://127.0.0.1:8000/healthz 2>/dev/null && break
  sleep 1
done
echo
curl -fsS http://127.0.0.1:8000/healthz >/dev/null \
  || { journalctl -u tracker -n 40 --no-pager; die "the API did not come up"; }

log "systemd: tracker-bot.service (bot worker, D-018)"
install -m 0644 "$SRC/deploy/tracker-bot.service" /etc/systemd/system/tracker-bot.service
systemctl daemon-reload
systemctl enable -q tracker-bot
systemctl restart tracker-bot

if [[ -n "$DOMAIN" ]]; then
  SITES=$(printf '%s, ' "$DOMAIN" "${ALIASES[@]}"); SITES=${SITES%, }
  log "Caddy: $SITES"
  sed "s/{{DOMAIN}}/$SITES/" "$SRC/deploy/Caddyfile" > /etc/caddy/Caddyfile.new
  caddy validate --adapter caddyfile --config /etc/caddy/Caddyfile.new
  mv /etc/caddy/Caddyfile.new /etc/caddy/Caddyfile
  systemctl reload caddy
  echo "check: curl https://$DOMAIN/healthz"
else
  log "Caddy: skipped (no domain given)"
fi

log "done"
cli="sudo systemd-run --pty --wait --collect -p User=tracker -p EnvironmentFile=/etc/tracker/env -p WorkingDirectory=$APP/api $APP/venv/bin/python -m app.cli"
if ! grep -q '^TG_TOKEN=.' /etc/tracker/env; then
  echo "next: put the bot token into /etc/tracker/env (TG_TOKEN=...) and your Telegram id into"
  echo "      telegram.allowed_user_ids in /etc/tracker/config.toml, then rerun this script and:"
fi
echo "  $cli tg-setup                         # webhook + menu button"
echo "  $cli link-telegram <login> <tg_id>    # only for a user created before Telegram login"
