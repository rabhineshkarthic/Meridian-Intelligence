#!/usr/bin/env bash
# Installs a daily Meridian Intelligence backup at 02:30 (macOS launchd, current user). NOT run automatically: run it yourself.
# Optional: BACKUP_DEST=/Volumes/<external drive>/marketradar-backups to keep the copies on another device.
# Remove with: launchctl unload ~/Library/LaunchAgents/com.marketradar.backup.plist && rm ~/Library/LaunchAgents/com.marketradar.backup.plist
set -euo pipefail
BACKEND="$(cd "$(dirname "$0")/.." && pwd)"
DEST="${BACKUP_DEST:-$BACKEND/backups/auto}"
PLIST="$HOME/Library/LaunchAgents/com.marketradar.backup.plist"
mkdir -p "$HOME/Library/LaunchAgents"
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.marketradar.backup</string>
  <key>WorkingDirectory</key><string>$BACKEND</string>
  <key>ProgramArguments</key><array>
    <string>$BACKEND/.venv/bin/python</string><string>$BACKEND/scripts/backup.py</string><string>backup</string>
    <string>--dest</string><string>$DEST</string><string>--keep</string><string>14</string>
  </array>
  <key>StartCalendarInterval</key><dict><key>Hour</key><integer>2</integer><key>Minute</key><integer>30</integer></dict>
  <key>StandardOutPath</key><string>$BACKEND/backups/backup-schedule.log</string>
  <key>StandardErrorPath</key><string>$BACKEND/backups/backup-schedule.log</string>
</dict></plist>
PL
launchctl unload "$PLIST" 2>/dev/null || true
launchctl load "$PLIST"
echo "Daily backup installed: $DEST (14 kept). Check with: .venv/bin/python scripts/healthcheck.py"
