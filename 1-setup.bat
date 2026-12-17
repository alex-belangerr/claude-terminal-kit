@echo off
title Claude Terminal Kit - Setup
cd /d "%~dp0"
echo.
echo === Claude Terminal Kit setup ===
echo.
python --version >nul 2>&1
if errorlevel 1 (
  echo Python was not found.
  echo Install it from https://www.python.org/downloads/
  echo During install, tick "Add python.exe to PATH", then run this file again.
  echo.
  pause
  exit /b 1
)
python --version
echo.
echo Creating a private Python environment in this folder (.venv)...
echo This keeps these packages separate from aider and anything else you have installed.
python -m venv .venv
if errorlevel 1 (
  echo Could not create the environment.
  pause
  exit /b 1
)
echo.
echo Installing packages (takes a minute)...
".venv\Scripts\python.exe" -m pip install --upgrade pip --quiet
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo Package install failed. Scroll up to see the error.
  pause
  exit /b 1
)
echo.
echo Setup complete.
echo Next: run 2-set-api-key.bat if you have not saved your key yet.
echo.
pause
