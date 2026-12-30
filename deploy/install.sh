#!/usr/bin/env bash
# Install Catalyst Radar on a lean Ubuntu server (1 CPU / 1GB RAM).
# Run as root from the repo root after copying/cloning to /opt/catalyst-radar.
set -euo pipefail
APP_DIR=/opt/catalyst-radar
id catalyst >/dev/null 2>&1 || useradd --system --home "$APP_DIR" --shell /usr/sbin/nologin catalyst
apt-get update -y
apt-get install -y python3 python3-venv python3-pip rsync
mkdir -p "$APP_DIR/data/parquet"
if [ "$(pwd)" != "$APP_DIR" ]; then
  rsync -a --exclude .venv --exclude data ./ "$APP_DIR"/
fi
python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install --upgrade pip
"$APP_DIR/.venv/bin/pip" install -r "$APP_DIR/requirements.txt"
[ -f "$APP_DIR/.env" ] || cp "$APP_DIR/.env.example" "$APP_DIR/.env"
chown -R catalyst:catalyst "$APP_DIR"
chmod 600 "$APP_DIR/.env"
cp "$APP_DIR"/deploy/catalyst-radar-*.service "$APP_DIR"/deploy/catalyst-radar-*.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now catalyst-radar-api.service
systemctl enable --now catalyst-radar-ingest.timer
systemctl enable --now catalyst-radar-parquet.timer
systemctl start catalyst-radar-ingest.service || true
echo "API: http://127.0.0.1:8000/health"
echo "Next: put HTTPS in front (Caddy/Nginx/Cloudflare Tunnel), set CATALYST_INGEST_TOKEN,"
echo "restrict CATALYST_CORS_ORIGINS to your Pages origin, deploy frontend/ to Cloudflare Pages."
