#!/usr/bin/env bash
# Nightly copy of turret clips and event logs off the device (Prompt 7). Runs as user pi.
# Needs an SSH key for BACKUP_TARGET (ssh-copy-id first). Copies only; never deletes on the far side.
set -euo pipefail
TARGET="${BACKUP_TARGET:?set BACKUP_TARGET, e.g. turret@nas.local:/volume1/turret}"
SRC=/home/pi/turret-data
cd /home/pi/turret/fire
for f in "$SRC"/events/events-*.jsonl; do
  [ -e "$f" ] || continue
  python3 eventlog.py verify "$f" || echo "WARNING: chain broken in $f" | logger -t turret-backup
done
rsync -a --partial --timeout=120 "$SRC/events" "$SRC/clips" "$TARGET/"
logger -t turret-backup "backup to $TARGET ok"
