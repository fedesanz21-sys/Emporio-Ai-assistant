#!/bin/bash
# Switches Emporio from Leo to an ElevenLabs voice, no file editing needed.
cd "$(dirname "$0")" || exit 1
[ -f .env ] || cp .env.example .env
echo
echo "  EMPORIO  |  Human voice"
echo "  -----------------------"
echo
echo "  1. Your browser opens ElevenLabs. Sign up for free (or sign in)."
echo "  2. Click \"Create API key\" (or \"Create Key\"), give it any name, and copy the key."
echo "     If it asks about permissions, \"Text to Speech\" is the one Emporio needs."
echo "  3. Come back here, press Cmd+V to paste it, then press Enter."
echo
echo "  His voice will be \"Brian\": a deep, warm American man. The free account has a"
echo "  monthly allowance; when it runs out he uses the Mac voice until it refills."
echo
HAS_KEY=""
grep -qE "^ELEVENLABS_API_KEY=.+" .env && HAS_KEY=1
if [ -z "$HAS_KEY" ]; then
  sleep 2
  open "https://elevenlabs.io/app/settings/api-keys"
else
  echo "  You already have a key saved. Press Enter without pasting to keep it."
fi
read -r -p "  Paste your ElevenLabs key here: " KEY
KEY="$(printf '%s' "$KEY" | tr -d '[:space:]')"
if [ -z "$KEY" ] && [ -n "$HAS_KEY" ]; then
  KEY="$(grep -E "^ELEVENLABS_API_KEY=" .env | head -1 | cut -d= -f2-)"
  echo "  Kept your current key."
fi
if [ -z "$KEY" ]; then
  echo "  Nothing was pasted. Run this again when you have the key."
  read -r -p "  Press Enter to close." _
  exit 1
fi
PY=.venv/bin/python
[ -x "$PY" ] || PY=python3
"$PY" - "$KEY" <<'PY'
import re, sys
from pathlib import Path
key = sys.argv[1]
env = Path(".env")
text = env.read_text(encoding="utf-8") if env.exists() else ""
for name, value in (("ELEVENLABS_API_KEY", key), ("VOICE_ENGINE", "elevenlabs")):
    line = f"{name}={value}"
    if re.search(rf"(?m)^{name}=.*$", text):
        text = re.sub(rf"(?m)^{name}=.*$", lambda m: line, text)
    else:
        text = text.rstrip("\n") + "\n" + line + "\n"
env.write_text(text, encoding="utf-8")
PY
echo
echo "  Saved. If Emporio is open, quit it (click the first dot, top left) and"
echo "  double-click run.command. He'll talk with the new voice."
echo "  To go back to Leo, put VOICE_ENGINE=auto in edit_settings.command."
read -r -p "  Press Enter to close." _
