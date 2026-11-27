#!/usr/bin/env bash
# Bootstrap the VPS (R-001, D-014): OS packages and SSH hardening. Debian 13.
# Idempotent: safe to run again.
#
#   sudo bash bootstrap.sh            # as the user that logs in with an SSH key
#
# Postgres is not touched here: the Debian 17 package is already installed (see roadmap R-001).
set -euo pipefail

[[ $EUID -eq 0 ]] || { echo "run as root: sudo bash $0" >&2; exit 1; }

log() { printf '\n== %s\n' "$*"; }

# --- Packages -------------------------------------------------------------------------------------
log "packages: python3-venv, curl, gnupg"
apt-get update -q
DEBIAN_FRONTEND=noninteractive apt-get install -y -q python3-venv curl gnupg

log "packages: caddy from its official apt repository (D-014)"
keyring=/usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/gpg.key | gpg --dearmor --yes -o "$keyring"
chmod 0644 "$keyring"
curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt \
  > /etc/apt/sources.list.d/caddy-stable.list
chmod 0644 /etc/apt/sources.list.d/caddy-stable.list
apt-get update -q
DEBIAN_FRONTEND=noninteractive apt-get install -y -q caddy
caddy version

# --- SSH: keys only -------------------------------------------------------------------------------
log "ssh: disable password login"
# Refuse to lock everyone out: the user who ran sudo (or root) must already have a key.
key_user=${SUDO_USER:-root}
key_home=$(getent passwd "$key_user" | cut -d: -f6)
if [[ ! -s "$key_home/.ssh/authorized_keys" ]]; then
  echo "no $key_home/.ssh/authorized_keys for $key_user — add a key first, SSH left unchanged" >&2
  exit 1
fi

# sshd takes the first value it sees and reads sshd_config.d/*.conf in name order,
# so 00- wins over 50-cloud-init.conf.
conf=/etc/ssh/sshd_config.d/00-keys-only.conf
cat > "$conf" <<'EOF'
# Managed by deploy/bootstrap.sh (R-001): SSH keys only.
PubkeyAuthentication yes
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin prohibit-password
EOF
chmod 0644 "$conf"

if ! sshd -t; then
  rm -f "$conf"
  echo "sshd config check failed — $conf removed, SSH left unchanged" >&2
  exit 1
fi
systemctl reload ssh
sshd -T | grep -Ei '^(pubkeyauthentication|passwordauthentication|kbdinteractiveauthentication|permitrootlogin) '

log "done"
