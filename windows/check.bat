@echo off
cd /d "%~dp0.."
".venv\Scripts\python.exe" -m emporio --check
echo.
echo Microphones on this PC (put the number in MIC_DEVICE in .env to pick one):
".venv\Scripts\python.exe" -c "import sounddevice as sd; [print('  ', i, d['name']) for i, d in enumerate(sd.query_devices()) if d['max_input_channels'] > 0]"
pause
