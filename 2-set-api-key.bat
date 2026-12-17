@echo off
title Claude Terminal Kit - Save API key
echo.
echo Paste your Claude Console API key (starts with sk-ant-) and press Enter.
echo It is saved for your Windows user, so you only do this once.
echo Right-click pastes in this window.
echo.
set /p KEY=API key: 
if "%KEY%"=="" (
  echo No key entered. Nothing saved.
  pause
  exit /b 1
)
setx ANTHROPIC_API_KEY "%KEY%" >nul
echo.
echo Saved. Open the start files by double-clicking them (new windows pick up the key).
echo To switch keys later, just run this file again.
echo.
pause
