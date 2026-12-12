@echo off
cd /d "%~dp0.."
echo Only needed if your Classroom is on a different Google account (like a school account) than your Gmail.
echo A browser window will open. Sign in with your SCHOOL account.
".venv\Scripts\python.exe" -m emporio --google-login --school
pause
