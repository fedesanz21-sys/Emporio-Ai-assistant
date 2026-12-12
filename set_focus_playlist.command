#!/bin/bash
# Tells Emporio which Spotify playlist "concentrate mode" plays (Lock In by default).
cd "$(dirname "$0")" || exit 1
[ -f .env ] || cp .env.example .env
echo
echo "  EMPORIO  |  Concentrate mode playlist"
echo "  -------------------------------------"
echo
echo "  1. In Spotify, open your Lock In playlist."
echo "  2. Click the three dots (...) under its name > Share > Copy link to playlist."
echo "  3. Come back here, press Cmd+V to paste it, then press Enter."
echo
read -r -p "  Paste the playlist link here: " LINK
LINK="$(printf '%s' "$LINK" | tr -d '[:space:]')"
PY=.venv/bin/python
[ -x "$PY" ] || PY=python3
if ! "$PY" - "$LINK" <<'PY'
import re, sys
from pathlib import Path
link = sys.argv[1]
m = re.search(r"playlist[/:]([A-Za-z0-9]{10,})", link)
if not m:
    print("\n  That isn't a Spotify playlist link (it should contain open.spotify.com/playlist/).")
    print("  Nothing was changed. Run this again and paste the playlist's link.")
    sys.exit(1)
env = Path(".env")
text = env.read_text(encoding="utf-8") if env.exists() else ""
line = f"FOCUS_PLAYLIST_LINK=https://open.spotify.com/playlist/{m.group(1)}"
if re.search(r"(?m)^FOCUS_PLAYLIST_LINK=.*$", text):
    text = re.sub(r"(?m)^FOCUS_PLAYLIST_LINK=.*$", lambda _: line, text)
else:
    text = text.rstrip("\n") + "\n" + line + "\n"
env.write_text(text, encoding="utf-8")
print("\n  Saved. \"Emporio, concentrate mode\" now plays that playlist.")
PY
then
  echo
  read -r -p "  Press Enter to close." _
  exit 1
fi
echo
echo "  If Emporio is open, quit it (click the first dot, top left) and double-click run.command."
read -r -p "  Press Enter to close." _
