#!/bin/bash
# Creates "Momentum Scanner.app" on your Mac desktop. Run: bash install_desktop_icon_mac.sh
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
APP="$HOME/Desktop/Momentum Scanner.app"
PY="$(command -v python3)"
rm -rf "$APP"
osacompile -o "$APP" -e "do shell script \"cd '$HERE' && nohup '$PY' -m streamlit run app.py > /tmp/momentum_scanner.log 2>&1 &\""
# icon
TMP="$(mktemp -d)/icon.iconset"; mkdir -p "$TMP"
for s in 16 32 64 128 256 512; do
  sips -z $s $s "$HERE/assets/icon.png" --out "$TMP/icon_${s}x${s}.png" >/dev/null
  d=$((s*2)); sips -z $d $d "$HERE/assets/icon.png" --out "$TMP/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$TMP" -o "$APP/Contents/Resources/applet.icns"
touch "$APP"
echo "Desktop icon created: Momentum Scanner"
