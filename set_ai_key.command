#!/bin/bash
# Saves your free Gemini key into Emporio's settings, no file editing needed.
cd "$(dirname "$0")" || exit 1
[ -f .env ] || cp .env.example .env
echo
echo "  EMPORIO  |  AI key"
echo "  ------------------"
echo
echo "  1. Your browser opens Google AI Studio. Sign in with your Google account."
echo "  2. Click \"Create API key\", then the copy button next to the key."
echo "  3. Come back here, press Cmd+V to paste it, then press Enter."
echo
if ! grep -qE "^GEMINI_API_KEY=.+" .env; then
  sleep 2
  open "https://aistudio.google.com/apikey"
fi
HAS_KEY=""
grep -qE "^GEMINI_API_KEY=.+" .env && HAS_KEY=1
if [ -n "$HAS_KEY" ]; then
  echo "  You already have a key saved. Press Enter without pasting to keep it."
fi
read -r -p "  Paste your Gemini key here: " KEY
KEY="$(printf '%s' "$KEY" | tr -d '[:space:]')"
if [ -z "$KEY" ] && [ -n "$HAS_KEY" ]; then
  echo "  Kept your current key."
  exit 0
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
line = f"GEMINI_API_KEY={key}"
if re.search(r"(?m)^GEMINI_API_KEY=.*$", text):
    text = re.sub(r"(?m)^GEMINI_API_KEY=.*$", lambda m: line, text)
else:
    text = line + "\n" + text
env.write_text(text, encoding="utf-8")
PY
echo
echo "  Saved. Checking that it works..."
if [ -x .venv/bin/python ]; then
  .venv/bin/python -m emporio --check 2>/dev/null | grep -i "AI "
fi
echo
echo "  If Emporio is open, quit it (click the first dot, top left) and double-click run.command."
read -r -p "  Press Enter to close." _
