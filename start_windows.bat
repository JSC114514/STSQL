@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PIP_CACHE_DIR=%~dp0.cache\pip"
set "SAFETRAJ_CURATION_DB=%~dp0var\curation.sqlite3"
py -3 -c "import sys;sys.exit(sys.version_info<(3,10))" >nul 2>&1
if errorlevel 1 goto try_python
py -3 scripts\start_local.py %*
goto finish
:try_python
python -c "import sys;sys.exit(sys.version_info<(3,10))" >nul 2>&1
if errorlevel 1 goto no_python
python scripts\start_local.py %*
:finish
set "rc=%ERRORLEVEL%"
if not "%rc%"=="0" pause
exit /b %rc%
:no_python
echo Install Python 3.10 or later, then double-click this file again.
pause
exit /b 1
