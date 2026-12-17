@echo off
title Claude Chat
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run 1-setup.bat first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" chat.py
if errorlevel 1 pause
