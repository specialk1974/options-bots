#!/usr/bin/env bash
# One-time setup on a fresh Ubuntu 24.04 cloud server. Run as root:
#
#   git clone https://github.com/specialk1974/options-bots /opt/options-bots
#   bash /opt/options-bots/deploy/setup.sh
#
# It installs Docker, turns on the firewall, makes a login password, gets a free HTTPS
# address, starts the bots, and checks for updates every night after the US market closes.
# Safe to run again: it keeps your password and trade history.
set -euo pipefail

DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$DIR"
[ "$(id -u)" = 0 ] || { echo "Please run as root (or with sudo)."; exit 1; }

echo "==> Installing Docker, git and the firewall"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq docker.io docker-compose-v2 git ufw curl >/dev/null
systemctl enable --now docker >/dev/null

# Small servers have 1 GB of memory; a swap file stops the build from running out.
if ! swapon --show | grep -q . && [ ! -f /swapfile ]; then
  echo "==> Adding a 1 GB swap file"
  fallocate -l 1G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

echo "==> Firewall: only SSH and the web (80/443) are open"
ufw allow OpenSSH >/dev/null
ufw allow 80/tcp >/dev/null
ufw allow 443/tcp >/dev/null
ufw --force enable >/dev/null

if [ ! -f .env ]; then
  echo "==> Creating your dashboard login"
  IP="$(curl -4 -fsS https://api.ipify.org || hostname -I | awk '{print $1}')"
  DOMAIN="${DOMAIN:-${IP//./-}.sslip.io}"
  PASSWORD="$(tr -dc 'A-Za-z0-9' </dev/urandom | head -c 20 || true)"
  cat > .env <<ENV
# Dashboard address and login. Keep this file private.
DOMAIN=$DOMAIN
OPTIONSBOTS_USER=admin
OPTIONSBOTS_PASSWORD=$PASSWORD
# Optional: Alpaca paper keys (you can also paste them in the dashboard's Settings).
ALPACA_API_KEY=
ALPACA_SECRET_KEY=
ENV
  chmod 600 .env
fi

mkdir -p data-server
chown -R 1000:1000 data-server

echo "==> Building and starting the bots (first build takes a few minutes)"
docker compose up -d --build

echo "==> Nightly update check (11:30 PM UTC, after the US market closes)"
cat > /etc/cron.d/options-bots <<CRON
30 23 * * * root $DIR/deploy/update.sh >> /var/log/options-bots-update.log 2>&1
CRON

set -a; . ./.env; set +a
echo
echo "  All done. Open your dashboard (the HTTPS certificate can take a minute):"
echo
echo "    https://$DOMAIN"
echo "    username: $OPTIONSBOTS_USER"
echo "    password: $OPTIONSBOTS_PASSWORD"
echo
echo "  Save the password in your password manager. To see it again: cat $DIR/.env"
