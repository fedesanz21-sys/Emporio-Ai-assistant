#!/bin/bash
cd "$(dirname "$0")" || exit 1
echo "Connects Spotify Premium so Emporio can play any song you ask for."
echo "Put your SPOTIFY_CLIENT_ID in .env first (see README)."
.venv/bin/python -m emporio --spotify-login
read -r -p "Press Enter to close." _
