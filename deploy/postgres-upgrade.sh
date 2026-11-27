#!/usr/bin/env bash
# Upgrade the Debian Postgres 17 cluster to Postgres 18 from PGDG (R-001, D-021). Debian 13.
#
#   sudo bash postgres-upgrade.sh
#
# Safe order: dump everything → install 18 → pg_upgradecluster (copy mode, the 17 data is not touched).
# Result: 18/main on port 5432; 17/main stopped on another port, kept until you drop it by hand:
#   sudo pg_dropcluster 17 main && sudo apt-get purge -y postgresql-17
set -euo pipefail

[[ $EUID -eq 0 ]] || { echo "run as root: sudo bash $0" >&2; exit 1; }

OLD=17
NEW=18
log() { printf '\n== %s\n' "$*"; }
port_of() { pg_lsclusters -h | awk -v v="$1" '$1==v && $2=="main" {print $3}'; }

if [[ "$(port_of "$NEW")" == 5432 ]]; then
  echo "$NEW/main already serves port 5432 — nothing to do"
  pg_lsclusters
  exit 0
fi
[[ "$(port_of "$OLD")" == 5432 ]] || { echo "$OLD/main is not on port 5432 — stopping, check pg_lsclusters" >&2; exit 1; }

log "databases in $OLD/main"
sudo -u postgres psql -p 5432 -X -Atc \
  "select datname || '  ' || pg_size_pretty(pg_database_size(datname)) from pg_database where not datistemplate"

log "full dump of $OLD/main"
backup_dir=/var/backups/postgresql
install -d -m 0700 -o postgres -g postgres "$backup_dir"
backup="$backup_dir/pg$OLD-before-upgrade-$(date +%F-%H%M%S).sql.gz"
sudo -u postgres pg_dumpall -p 5432 | gzip > "$backup"
chmod 0600 "$backup"
ls -lh "$backup"

log "PGDG repository and postgresql-$NEW"
DEBIAN_FRONTEND=noninteractive apt-get install -y -q postgresql-common
/usr/share/postgresql-common/pgdg/apt.postgresql.org.sh -y
DEBIAN_FRONTEND=noninteractive apt-get install -y -q "postgresql-$NEW"

# The package creates an empty $NEW/main on a spare port; pg_upgradecluster needs that name free.
# Only an empty, freshly created cluster can be here: the "already on 5432" case exited above.
if [[ -n "$(port_of "$NEW")" ]]; then
  log "dropping the empty $NEW/main created by the package"
  pg_dropcluster --stop "$NEW" main
fi

log "pg_upgradecluster $OLD → $NEW (pg_upgrade, copy mode)"
pg_upgradecluster -v "$NEW" -m upgrade "$OLD" main

log "result"
pg_lsclusters
sudo -u postgres psql -p 5432 -X -Atc "select version()"
echo "dump kept at $backup"
