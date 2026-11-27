#!/usr/bin/env bash
# Upload the working tree's api/ and deploy/ to the server's ~/tracker-src (R-001). No sudo needed.
#
#   bash deploy/upload.sh <ssh-host>
#
# Then on the server: sudo bash ~/tracker-src/deploy/install.sh [domain]
set -euo pipefail

host=${1:?usage: bash deploy/upload.sh <ssh-host>}
cd "$(dirname "$0")/.."
tar --exclude=__pycache__ --exclude='*.pyc' --exclude='.env*' -czf - api deploy config.example.toml \
  | ssh "$host" 'rm -rf ~/tracker-src && mkdir ~/tracker-src && tar -xzf - -C ~/tracker-src'
echo "uploaded to $host:~/tracker-src"
