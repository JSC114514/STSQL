@echo off
setlocal
cd /d "%~dp0"
git pull --ff-only
if errorlevel 1 (
  echo Git update did not complete. Check the message above.
  pause
  exit /b 1
)
call start_windows.bat %*
exit /b %ERRORLEVEL%
