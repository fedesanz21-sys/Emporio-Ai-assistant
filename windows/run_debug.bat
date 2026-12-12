@echo off
rem Same as run.bat but keeps a console open with live logs, for troubleshooting.
cd /d "%~dp0.."
".venv\Scripts\python.exe" -m emporio
pause
