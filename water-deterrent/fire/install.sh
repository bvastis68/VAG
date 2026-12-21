#!/usr/bin/env bash
# Prompt 6 install on the turret Pi. Run after vision/install.sh (Prompt 4).
set -euo pipefail
sudo apt-get update
sudo apt-get install -y python3-serial python3-yaml python3-gpiozero espeak-ng ffmpeg alsa-utils
# I2S amp (MAX98357A) for the speaker
grep -q "^dtoverlay=max98357a" /boot/firmware/config.txt || echo "dtoverlay=max98357a" | sudo tee -a /boot/firmware/config.txt
mkdir -p /home/pi/turret-data/events /home/pi/turret-data/clips
python3 /home/pi/turret/fire/make_sounds.py
sudo cp /home/pi/turret/fire/turret-fire.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable turret-fire
echo "Installed. Reboot once (for the speaker overlay), then: sudo systemctl start turret-fire"
echo "The turret always boots DISARMED. Arming needs the key ON and an 'arm' command from the app."
