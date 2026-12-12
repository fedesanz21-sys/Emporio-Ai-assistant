@echo off
cd /d "%~dp0.."
echo Connects Spotify Premium so Emporio can play any song you ask for.
echo Put your SPOTIFY_CLIENT_ID in .env first (see README).
".venv\Scripts\python.exe" -m emporio --spotify-login
pause
