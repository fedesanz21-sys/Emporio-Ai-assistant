@echo off
rem Updates Emporio to the newest version on GitHub. Your settings (.env), sign-ins,
rem memory (data folder) and installed packages (.venv) are never touched.
rem This file replaces itself during the update, so it runs from a temporary copy.
if "%EMPORIO_DIR%"=="" (
  for %%I in ("%~dp0..") do set "EMPORIO_DIR=%%~fI"
  copy /y "%~f0" "%TEMP%\emporio-update.bat" >nul
  call "%TEMP%\emporio-update.bat"
  exit /b
)
cd /d "%EMPORIO_DIR%"
set "REPO=fedesanz21-sys/Emporio-Ai-assistant"
echo.
echo   EMPORIO  ^|  Update
echo.
echo   Downloading the newest version...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ErrorActionPreference='Stop';" ^
  "$t = Join-Path $env:TEMP ('emporio-update-' + [guid]::NewGuid());" ^
  "New-Item -ItemType Directory $t | Out-Null;" ^
  "Invoke-WebRequest -UseBasicParsing ('https://codeload.github.com/' + $env:REPO + '/zip/refs/heads/main') -OutFile (Join-Path $t 'new.zip');" ^
  "Expand-Archive (Join-Path $t 'new.zip') (Join-Path $t 'src');" ^
  "$new = Get-ChildItem (Join-Path $t 'src') -Directory | Select-Object -First 1;" ^
  "if (-not (Test-Path (Join-Path $new.FullName 'emporio\__main__.py'))) { throw 'not Emporio' }" ^
  "$old = if (Test-Path 'requirements.txt') { (Get-FileHash 'requirements.txt').Hash } else { '' };" ^
  "$newReq = (Get-FileHash (Join-Path $new.FullName 'requirements.txt')).Hash;" ^
  "foreach ($p in '.env','data','.venv','credentials.json') { Remove-Item -Recurse -Force -ErrorAction SilentlyContinue (Join-Path $new.FullName $p) }" ^
  "Copy-Item -Recurse -Force (Join-Path $new.FullName '*') .;" ^
  "Remove-Item -Recurse -Force $t;" ^
  "if ($old -ne $newReq) { exit 3 } else { exit 0 }"
set "RESULT=%ERRORLEVEL%"
if "%RESULT%"=="3" (
  echo   This version needs new parts. Running setup...
  call "%EMPORIO_DIR%\windows\setup.bat"
  exit /b
)
if not "%RESULT%"=="0" (
  echo   The update failed. Check your internet and try again. Nothing private was changed.
  pause
  exit /b 1
)
echo.
echo   Updated. Your settings, sign-ins and memory are unchanged.
echo   If Emporio is open, close it and start it again.
pause
