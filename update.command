#!/bin/bash
# Updates Emporio to the newest version on GitHub. Your settings (.env), sign-ins,
# memory (data folder) and the installed Python packages (.venv) are never touched.
# This file replaces itself during the update, so it runs from a temporary copy.
if [ -z "$EMPORIO_DIR" ]; then
  SELF_COPY="$(mktemp /tmp/emporio-updater.XXXXXX)" || exit 1
  cp "$0" "$SELF_COPY"
  EMPORIO_DIR="$(cd "$(dirname "$0")" && pwd)" exec bash "$SELF_COPY"
fi
cd "$EMPORIO_DIR" || exit 1
REPO="fedesanz21-sys/Emporio-Ai-assistant"
BRANCH="main"
echo
echo "  EMPORIO  |  Update"
echo "  ------------------"
echo
TMP="$(mktemp -d /tmp/emporio-update.XXXXXX)" || exit 1
# Clean up the download, and the temporary copy of this file (never the real one).
trap 'rm -rf "$TMP"; case "$0" in /tmp/emporio-updater.*) rm -f "$0" ;; esac' EXIT
echo "  Downloading the newest version..."
if ! curl -fsSL --retry 2 -o "$TMP/new.zip" "https://codeload.github.com/$REPO/zip/refs/heads/$BRANCH"; then
  echo "  Couldn't download it. Check your internet (and that the GitHub repo is public)."
  read -r -p "  Press Enter to close." _
  exit 1
fi
if ! unzip -q "$TMP/new.zip" -d "$TMP/src"; then
  echo "  The download was damaged. Try again."
  read -r -p "  Press Enter to close." _
  exit 1
fi
NEW="$(find "$TMP/src" -mindepth 1 -maxdepth 1 -type d | head -1)"
if [ ! -f "$NEW/emporio/__main__.py" ] || [ ! -f "$NEW/requirements.txt" ]; then
  echo "  That download doesn't look like Emporio. Nothing was changed."
  read -r -p "  Press Enter to close." _
  exit 1
fi
# Never overwrite private or installed things.
rm -rf "$NEW/.env" "$NEW/data" "$NEW/.venv" "$NEW/credentials.json"

OLD_REQ="$(shasum requirements.txt 2>/dev/null | cut -d' ' -f1)"
NEW_REQ="$(shasum "$NEW/requirements.txt" | cut -d' ' -f1)"

if pgrep -f "python -m emporio" >/dev/null 2>&1; then
  WAS_RUNNING=1
  pkill -f ".venv/bin/python -m emporio" 2>/dev/null
  pkill -f ".venv/bin/pythonw -m emporio" 2>/dev/null
  sleep 1
fi

cp -R "$NEW/." ./ || { echo "  Copying the new files failed."; read -r -p "  Press Enter to close." _; exit 1; }
chmod +x ./*.command 2>/dev/null
xattr -dr com.apple.quarantine . 2>/dev/null

if [ ! -x .venv/bin/python ] || [ "$OLD_REQ" != "$NEW_REQ" ]; then
  echo "  This version needs new parts. Running setup..."
  ./setup.command
  exit 0
fi

echo
echo "  Updated. Your settings, sign-ins and memory are unchanged."
if [ -n "$WAS_RUNNING" ]; then
  echo "  Starting Emporio again..."
  ./run.command >/dev/null 2>&1 &
  sleep 2
fi
echo
read -r -p "  Press Enter to close." _
