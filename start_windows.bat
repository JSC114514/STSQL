@echo off
setlocal
set "PYTHONUTF8=1"
set "PIP_CACHE_DIR=%~dp0.cache\pip"
if exist "%~dp0.venv\Scripts\python.exe" goto use_venv
py -3 -c "import sys;sys.exit(sys.version_info<(3,10))" >nul 2>&1
if errorlevel 1 goto try_python
py -3 "%~dp0scripts\start_local.py" %*
goto finish
:try_python
python -c "import sys;sys.exit(sys.version_info<(3,10))" >nul 2>&1
if errorlevel 1 goto no_python
python "%~dp0scripts\start_local.py" %*
goto finish
:use_venv
"%~dp0.venv\Scripts\python.exe" "%~dp0scripts\start_local.py" %*
:finish
set "rc=%ERRORLEVEL%"
if not "%rc%"=="0" pause
exit /b %rc%
:no_python
echo Install Python 3.10 or later, then double-click this file again.
pause
exit /b 1
