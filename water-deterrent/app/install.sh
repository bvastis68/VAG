#!/usr/bin/env bash
# Install the phone app on the turret Pi (Prompt 8). Run from /home/pi/turret/app as user pi.
set -euo pipefail
cd "$(dirname "$0")"
sudo apt-get install -y python3-yaml python3-paho-mqtt
mkdir -p /home/pi/turret-data
touch /home/pi/turret-data/app-users.json && chmod 600 /home/pi/turret-data/app-users.json
[ -s /home/pi/turret-data/app-users.json ] || echo '{}' > /home/pi/turret-data/app-users.json
if ! sudo grep -q '^TURRET_CMD_KEY=' /etc/turret/secrets.env 2>/dev/null; then
  echo "Adding a new TURRET_CMD_KEY to /etc/turret/secrets.env"
  python3 manage.py genkey | sudo tee -a /etc/turret/secrets.env >/dev/null
  sudo chmod 600 /etc/turret/secrets.env
fi
sudo cp turret-app.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now turret-app
sudo systemctl restart turret-fire || true      # picks up the command key
echo "Next: python3 manage.py adduser <name> --role owner, then sudo tailscale serve --bg 8080"
