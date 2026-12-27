@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PY=python.exe"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
"%PY%" -s -m gpsl1 --gui %*
if errorlevel 1 (
  echo.
  echo Install Python 3.11 or 3.12 with Tk, then follow README.md.
  pause
  exit /b 1
)
endlocal
