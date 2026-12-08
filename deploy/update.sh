#!/usr/bin/env bash
# Pull the latest version from GitHub and restart the bots if anything changed.
# Runs every night from cron (see setup.sh). Run it yourself any time: bash deploy/update.sh
# Your settings and trade history live in data-server/ and are kept.
set -euo pipefail
cd "$(dirname "$0")/.."
git fetch -q origin main
if [ "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" ] && [ "${1:-}" != "--force" ]; then
  echo "$(date -u '+%F %T') up to date ($(git rev-parse --short HEAD))"
  exit 0
fi
git merge -q --ff-only origin/main
echo "$(date -u '+%F %T') updating to $(git rev-parse --short HEAD)"
docker compose up -d --build
docker image prune -f >/dev/null
