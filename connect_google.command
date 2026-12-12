#!/bin/bash
cd "$(dirname "$0")" || exit 1
echo "A browser window will open. Sign in with the Google account you use for Gmail and Classroom."
.venv/bin/python -m emporio --google-login
read -r -p "Press Enter to close." _
