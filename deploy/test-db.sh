#!/usr/bin/env bash
# Test database for the e2e suite (R-028): role app_test owns database "test-db" and nothing else.
# The suite drops and rebuilds the schema there, so it must never point at the real database.
#
#   sudo bash test-db.sh
#
# Rerun = a new password. The password goes to the calling user's ~/.pgpass (0600), never to the screen;
# the printed TEST_DATABASE_URL has no password in it.
set -euo pipefail

[[ $EUID -eq 0 ]] || { echo "run as root: sudo bash $0" >&2; exit 1; }
user=${SUDO_USER:?run it with sudo from your own account: the password goes to that account\'s ~/.pgpass}
home=$(getent passwd "$user" | cut -d: -f6)
pw=$(python3 -c 'import secrets; print(secrets.token_hex(24))')

sudo -u postgres psql -X -q -v ON_ERROR_STOP=1 -v pw="$pw" <<'SQL'
select 'create role app_test login' where not exists (select from pg_roles where rolname = 'app_test') \gexec
select format('alter role app_test login nosuperuser nocreatedb nocreaterole password %L', :'pw') \gexec
select 'create database "test-db" owner app_test' where not exists (select from pg_database where datname = 'test-db') \gexec
SQL

pgpass="$home/.pgpass"
touch "$pgpass"
grep -v ':test-db:app_test:' "$pgpass" > "$pgpass.new" || true
echo "127.0.0.1:5432:test-db:app_test:$pw" >> "$pgpass.new"
mv "$pgpass.new" "$pgpass"
chown "$user:" "$pgpass"
chmod 0600 "$pgpass"

url="postgresql://app_test@127.0.0.1:5432/test-db"
sudo -u "$user" psql "$url" -X -Atc "select 'connected as ' || current_user || ' to ' || current_database()"
echo "TEST_DATABASE_URL=$url"
