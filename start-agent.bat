@echo off
title Claude Agent
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run 1-setup.bat first.
  pause
  exit /b 1
)
set "WORKDIR=%~1"
if "%WORKDIR%"=="" (
  echo Tip: you can also drag a folder onto this file to open the agent there.
  set /p "WORKDIR=Folder for Claude to work in (Enter for C:\): "
)
if "%WORKDIR%"=="" set "WORKDIR=C:\"
if not exist "%WORKDIR%" (
  echo That folder does not exist: %WORKDIR%
  pause
  exit /b 1
)
".venv\Scripts\python.exe" agent.py "%WORKDIR%"
if errorlevel 1 pause
