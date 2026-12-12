#!/bin/bash
cd "$(dirname "$0")" || exit 1
echo "Only needed if your Classroom is on a different Google account (like a school account) than your Gmail."
echo "A browser window will open. Sign in with your SCHOOL account."
.venv/bin/python -m emporio --google-login --school
read -r -p "Press Enter to close." _
