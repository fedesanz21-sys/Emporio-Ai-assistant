@echo off
cd /d "%~dp0.."
rem Connects Gmail and Google Classroom. The first time it walks you through Google's free setup.
".venv\Scripts\python.exe" -m emporio --google-login
pause
