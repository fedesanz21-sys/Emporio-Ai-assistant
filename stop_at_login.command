#!/bin/bash
osascript -e 'tell application "System Events" to delete (every login item whose name is "run.command")' >/dev/null 2>&1
echo "Emporio will no longer start by itself."
read -r -p "Press Enter to close." _
