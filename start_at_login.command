#!/bin/bash
# Makes Emporio start by itself when you log in to the Mac.
cd "$(dirname "$0")" || exit 1
target="$(pwd)/run.command"
if osascript -e "tell application \"System Events\" to make login item at end with properties {path:\"$target\", hidden:true}" >/dev/null 2>&1; then
  echo "Done. Emporio will start when you log in. To undo, run stop_at_login.command."
else
  echo "macOS didn't let this script add it. Do it by hand (30 seconds):"
  echo "  System Settings > General > Login Items > click + under 'Open at Login'"
  echo "  and choose run.command in this folder."
  open "x-apple.systempreferences:com.apple.LoginItems-Settings.extension" 2>/dev/null
fi
read -r -p "Press Enter to close." _
