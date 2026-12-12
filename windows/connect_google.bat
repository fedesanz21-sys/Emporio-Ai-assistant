@echo off
cd /d "%~dp0.."
echo A browser window will open. Sign in with the Google account you use for Gmail and Classroom.
".venv\Scripts\python.exe" -m emporio --google-login
pause
