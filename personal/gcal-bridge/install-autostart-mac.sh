#!/bin/sh
# Starts the calendar bridge at every macOS sign-in (a launchd agent for this user only).
# Run after "python3 gcal_bridge.py login" works. Undo: ./install-autostart-mac.sh --remove
set -e
label=net.phonebox.gcal-bridge
plist="$HOME/Library/LaunchAgents/$label.plist"

if [ "$1" = "--remove" ]; then
  launchctl unload "$plist" 2>/dev/null || true
  rm -f "$plist"
  echo "Removed."
  exit 0
fi

python=$(command -v python3)
script="$(cd "$(dirname "$0")" && pwd)/gcal_bridge.py"
mkdir -p "$HOME/Library/LaunchAgents"
cat > "$plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$label</string>
  <key>ProgramArguments</key><array><string>$python</string><string>-I</string><string>$script</string><string>serve</string></array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>60</integer>
</dict>
</plist>
EOF
launchctl unload "$plist" 2>/dev/null || true
launchctl load "$plist"
echo "Installed and started. Address for PhoneBox:"
"$python" -I "$script" url
