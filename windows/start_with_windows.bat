@echo off
rem Makes Emporio start automatically when you log in to Windows.
cd /d "%~dp0.."
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$s = (New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Startup') + '\Emporio.lnk');" ^
  "$s.TargetPath = '%~dp0..\.venv\Scripts\pythonw.exe';" ^
  "$s.Arguments = '-m emporio';" ^
  "$s.WorkingDirectory = '%~dp0..';" ^
  "$s.IconLocation = '%~dp0..\emporio\ui\emporio.ico';" ^
  "$s.Save()"
echo Emporio will now start when you log in. To undo, run stop_starting_with_windows.bat.
pause
