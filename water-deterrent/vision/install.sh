#!/usr/bin/env bash
# Turret vision install for Raspberry Pi 5 + AI HAT+ (Raspberry Pi OS 64-bit).
# Run as the normal user from this folder:  bash install.sh
set -euo pipefail

echo "== 1/6 Update OS and firmware"
sudo apt update && sudo apt full-upgrade -y
sudo rpi-eeprom-update -a || true

echo "== 2/6 PCIe Gen 3 for the AI HAT+"
CFG=/boot/firmware/config.txt
grep -q '^dtparam=pciex1_gen=3' "$CFG" || echo 'dtparam=pciex1_gen=3' | sudo tee -a "$CFG"

echo "== 3/6 Hailo runtime, camera stack, Python libs"
sudo apt install -y hailo-all python3-picamera2 python3-opencv python3-yaml python3-numpy \
  mosquitto mosquitto-clients bluez

echo "== 4/6 Python venv (uses system picamera2/hailo, adds MQTT v2 + BLE)"
python3 -m venv --system-site-packages "$HOME/turret-venv"
"$HOME/turret-venv/bin/pip" install --upgrade "paho-mqtt>=2.0" "bleak>=0.22"

echo "== 5/6 Data folders"
mkdir -p "$HOME/turret-data/crops" "$HOME/turret-data/clips"

echo "== 6/6 Service"
sed "s#__DIR__#$(pwd)#g; s#__USER__#$USER#g; s#__HOME__#$HOME#g" turret-vision.service | \
  sudo tee /etc/systemd/system/turret-vision.service >/dev/null
sudo systemctl daemon-reload
echo
echo "Done. Reboot now (sudo reboot), then run the checks in outputs/04-vision.md Part C."
