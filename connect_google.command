#!/bin/bash
# Connects Gmail and Google Classroom. The first time it walks you through
# Google's free setup page by page; after that it only signs you in.
cd "$(dirname "$0")" || exit 1
.venv/bin/python -m emporio --google-login
echo
read -r -p "  Press Enter to close." _
