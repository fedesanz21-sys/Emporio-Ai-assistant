#!/bin/bash
# Only needed if your Classroom is on a different Google account (like a school
# account) than your Gmail. Run connect_google.command first.
cd "$(dirname "$0")" || exit 1
.venv/bin/python -m emporio --google-login --school
echo
read -r -p "  Press Enter to close." _
