#!/bin/sh
# personal build: runs layout_sync.py every minute on this Mac (launchd). Run: sh personal/layout-sync/install-mac.sh
# Remove: launchctl bootout gui/$(id -u)/personal.phonebox.layout-sync; rm ~/Library/LaunchAgents/personal.phonebox.layout-sync.plist
set -e
here="$(cd "$(dirname "$0")" && pwd)"
py="$(command -v python3)"
label=personal.phonebox.layout-sync
plist="$HOME/Library/LaunchAgents/$label.plist"
mkdir -p "$HOME/Library/LaunchAgents" "$HOME/.phonebox-layout-sync"
cat > "$plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$label</string>
  <key>ProgramArguments</key>
  <array><string>$py</string><string>-I</string><string>$here/layout_sync.py</string><string>sync</string></array>
  <key>EnvironmentVariables</key>
  <dict><key>PATH</key><string>$(dirname "$py"):$(dirname "$(command -v git)"):/usr/bin:/bin</string></dict>
  <key>StartInterval</key><integer>60</integer>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>/dev/null</string>
  <key>StandardErrorPath</key><string>$HOME/.phonebox-layout-sync/launchd.err</string>
</dict>
</plist>
EOF
launchctl bootout "gui/$(id -u)/$label" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$plist"
echo "Pronto: o layout sincroniza a cada minuto. Registro: ~/.phonebox-layout-sync/sync.log"
