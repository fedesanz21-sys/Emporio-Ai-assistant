@echo off
setlocal
cd /d "%~dp0.."
title Emporio setup
echo.
echo   EMPORIO  ^|  setup
echo   ------------------
echo.

where py >nul 2>nul
if errorlevel 1 (
  echo   Python is not installed.
  echo   Install Python 3.12 from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo   Creating Emporio's Python environment...
  py -3.12 -m venv .venv 2>nul || py -3 -m venv .venv
  if errorlevel 1 (
    echo   Could not create the environment.
    pause
    exit /b 1
  )
)

echo   Installing components (first time takes a few minutes)...
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo   Installing failed. Scroll up to see the error.
  pause
  exit /b 1
)

if not exist ".env" (
  copy ".env.example" ".env" >nul
  echo   Created .env  -  opening it so you can paste your free Gemini key (aistudio.google.com/apikey).
  start "" notepad ".env"
)

echo.
echo   Downloading the speech model (one time)...
".venv\Scripts\python.exe" -c "from faster_whisper import WhisperModel; from emporio.config import settings; WhisperModel(settings.whisper_model, device='cpu', compute_type='int8')"

echo.
echo   Done. Next:
echo     1. Paste your free Gemini key after GEMINI_API_KEY= in .env and save it.
echo     2. Run connect_google.bat to link Gmail and Classroom.
echo     3. Double-click run.bat to start Emporio.
echo.
pause
