#!/bin/bash
# Starts Emporio in the background. This Terminal window can be closed afterwards.
cd "$(dirname "$0")" || exit 1
if [ ! -x ".venv/bin/python" ]; then
  echo "Run setup.command first."
  read -r -p "Press Enter to close." _
  exit 1
fi
mkdir -p data
# Started from Terminal on purpose: macOS then asks once for the microphone for Terminal,
# and Emporio keeps that permission. start_new_session detaches it from this window.
.venv/bin/python - <<'PY'
import subprocess, sys
log = open("data/terminal.log", "ab")
subprocess.Popen([".venv/bin/python", "-m", "emporio"], stdin=subprocess.DEVNULL,
                 stdout=log, stderr=log, start_new_session=True)
PY
echo
echo "  Emporio is starting. You can close this window."
echo
exit 0
