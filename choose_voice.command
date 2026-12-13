#!/bin/bash
# Plays the voices installed on this Mac and saves the one you pick as Emporio's voice.
cd "$(dirname "$0")" || exit 1
if [ ! -x ".venv/bin/python" ]; then
  echo "Run setup.command first."
  read -r -p "Press Enter to close." _
  exit 1
fi
[ -f .env ] || cp .env.example .env
if .venv/bin/python -m emporio.choose_voice; then
  if pgrep -f "python -m emporio$" >/dev/null 2>&1 || pgrep -f "pythonw* -m emporio$" >/dev/null 2>&1; then
    echo "  Restarting Emporio with the new voice..."
    pkill -f ".venv/bin/python -m emporio$" 2>/dev/null
    pkill -f ".venv/bin/pythonw -m emporio$" 2>/dev/null
    sleep 1
    ./run.command >/dev/null 2>&1
  else
    echo "  Start Emporio (run.command) to hear him with it."
  fi
fi
echo
read -r -p "  Press Enter to close." _
