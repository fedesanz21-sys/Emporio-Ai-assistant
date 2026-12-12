#!/bin/bash
# Emporio setup for Mac. Double-click it (first time: right-click > Open).
cd "$(dirname "$0")" || exit 1
clear
echo
echo "  EMPORIO  |  setup"
echo "  ------------------"
echo

finish() { echo; read -r -p "  Press Enter to close this window." _; exit "${1:-0}"; }

# Find Python 3.10 to 3.14. Prefer 3.13, which every part of Emporio supports.
good_python() {
  "$1" -c 'import sys; sys.exit(0 if (3, 10) <= sys.version_info[:2] < (3, 15) else 1)' >/dev/null 2>&1
}
PY=""
for v in 3.13 3.12 3.11 3.14 3.10; do
  for c in "/Library/Frameworks/Python.framework/Versions/$v/bin/python$v" \
           "/opt/homebrew/bin/python$v" "/usr/local/bin/python$v" "$(command -v "python$v" 2>/dev/null)"; do
    if [ -n "$c" ] && [ -x "$c" ] && good_python "$c"; then PY="$c"; break 2; fi
  done
done
# Apple's own /usr/bin/python3 is a stub until the developer tools are installed: only use it if they are.
if [ -z "$PY" ] && command -v python3 >/dev/null 2>&1; then
  c="$(command -v python3)"
  if [ "$c" != "/usr/bin/python3" ] || xcode-select -p >/dev/null 2>&1; then
    good_python "$c" && PY="$c"
  fi
fi
if [ -z "$PY" ]; then
  echo "  Python is not installed yet."
  echo "  Opening the download page: get the macOS installer for Python 3.13,"
  echo "  install it, then double-click setup.command again."
  open "https://www.python.org/downloads/macos/"
  finish 1
fi
echo "  Using $("$PY" --version) at $PY"

if [ ! -x ".venv/bin/python" ]; then
  echo "  Creating Emporio's Python environment..."
  "$PY" -m venv .venv || { echo "  Could not create the environment."; finish 1; }
fi

echo "  Installing components (the first time takes a few minutes)..."
.venv/bin/python -m pip install --upgrade pip >/dev/null
# Only ready-made packages: newer versions of some parts (like cryptography) no longer
# ship them for Intel Macs, and pip would otherwise try to compile them and fail.
# proxy_tools is tiny pure Python with no ready-made package, so it goes first.
.venv/bin/python -m pip install proxy_tools >/dev/null
if ! .venv/bin/python -m pip install --only-binary=:all: -r requirements.txt; then
  echo
  echo "  Installing failed. Scroll up to see the error."
  if [ "$(uname -m)" = "x86_64" ]; then
    echo "  On an older Intel Mac, installing Python 3.12 instead of 3.13 usually fixes it:"
    echo "  install it from python.org, delete the .venv folder here, and run setup again."
  fi
  finish 1
fi

mkdir -p data
[ -f ".env" ] || cp .env.example .env
# Older installs used the slower "small" speech model by default: switch to the fast one.
if grep -q "^WHISPER_MODEL=small$" .env; then
  sed -i '' 's/^WHISPER_MODEL=small$/WHISPER_MODEL=base/' .env
  echo "  Switched speech recognition to the faster model."
fi

echo
echo "  Downloading the speech model (one time)..."
.venv/bin/python -m emporio --download-model

# Let every helper script be double-clicked.
chmod +x ./*.command 2>/dev/null
xattr -d com.apple.quarantine ./*.command >/dev/null 2>&1

# Emporio needs a brain key. If there isn't one yet, get the free Gemini key now.
if ! .venv/bin/python -c "import sys; from emporio.config import settings as s; sys.exit(0 if (s.gemini_api_key or s.groq_api_key or s.brain_provider == 'claude') else 1)" 2>/dev/null; then
  echo
  echo "  Last step: Emporio's free brain key."
  ./set_ai_key.command
fi

echo
echo "  Done. Next:"
echo "    1. Double-click connect_google.command to link Gmail and Classroom."
echo "    2. Double-click run.command to start Emporio. Allow the microphone when asked."
finish 0
