#!/bin/sh
# macOS: registers a LaunchAgent that starts the app (minimized) when you log in.
# Run from the app folder:   sh install_launchagent.sh
# Remove it again with:      launchctl unload ~/Library/LaunchAgents/com.yomiage-tagvoice.app.plist
#                            rm ~/Library/LaunchAgents/com.yomiage-tagvoice.app.plist
# NOTE: tried on a real Mac on 2026-12-19 (MacBook Air, Apple M5, macOS 27.2): the plist was
# written, launchd listed the job, and the app started minimized and answered on 127.0.0.1:8765.
# Not checked: the start after logging out and in again (only the start at registration was seen).
set -eu

LABEL="com.yomiage-tagvoice.app"
APP_DIR="$(cd "$(dirname "$0")" && pwd)"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"

# Use the virtual environment in this folder if there is one, otherwise python3 from PATH.
PYTHON=""
for candidate in "$APP_DIR/.venv/bin/python3" "$APP_DIR/venv/bin/python3"; do
    if [ -x "$candidate" ]; then PYTHON="$candidate"; break; fi
done
if [ -z "$PYTHON" ]; then PYTHON="$(command -v python3)"; fi

mkdir -p "$HOME/Library/LaunchAgents" "$APP_DIR/logs"
cat > "$PLIST" <<PLIST_END
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>$LABEL</string>
    <key>ProgramArguments</key>
    <array>
        <string>$PYTHON</string>
        <string>$APP_DIR/yomiage_tagvoice.py</string>
        <string>--minimized</string>
    </array>
    <key>WorkingDirectory</key>
    <string>$APP_DIR</string>
    <key>RunAtLoad</key>
    <true/>
    <key>ProcessType</key>
    <string>Interactive</string>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key>
        <string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string>
    </dict>
    <key>StandardErrorPath</key>
    <string>$APP_DIR/logs/launchagent.err.log</string>
</dict>
</plist>
PLIST_END

launchctl unload "$PLIST" 2>/dev/null || true
launchctl load "$PLIST"
echo "Registered $LABEL"
echo "  plist:  $PLIST"
echo "  python: $PYTHON"
