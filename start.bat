@echo off
setlocal
title Claude Agent
cd /d "%~dp0"

rem  One file does everything:
rem    start.bat              set up if needed, ask for the key if needed, then start
rem    start.bat C:\my\proj   same, working in that folder (or drag a folder onto this file)
rem    start.bat --key        replace the saved API key, then start

rem ---- 1. Setup (first run, or after the folder was moved) ----
if not exist ".venv\Scripts\python.exe" goto setup
".venv\Scripts\python.exe" -c "import claude_agent_sdk, rich" >nul 2>&1
if errorlevel 1 goto setup
rem An older engine than this does not know the newest models (Opus 5.6, Sonnet 5.6).
set "MIN_SDK=0.2.201"
".venv\Scripts\python.exe" -c "import sys; from importlib.metadata import version; sys.exit(tuple(map(int, version('claude-agent-sdk').split('.'))) < tuple(map(int, '%MIN_SDK%'.split('.'))))" >nul 2>&1
if errorlevel 1 goto update
goto key

:update
echo Updating packages so the newest models work (takes a moment)...
".venv\Scripts\python.exe" -m pip install --upgrade -r requirements.txt --quiet
if errorlevel 1 echo Update failed. Carrying on with the packages already installed.
echo.
goto key

:setup
echo.
echo === First-time setup (takes a minute) ===
echo.
python --version >nul 2>&1
if errorlevel 1 goto nopython
echo Creating a private Python environment in this folder (.venv)...
python -m venv --clear .venv
if errorlevel 1 goto setupfailed
echo Installing packages...
".venv\Scripts\python.exe" -m pip install --upgrade pip --quiet
".venv\Scripts\python.exe" -m pip install -r requirements.txt --quiet
if errorlevel 1 goto setupfailed
echo Setup complete.
echo.
goto key

:nopython
echo Python was not found.
echo Install it from https://www.python.org/downloads/
echo During install, tick "Add python.exe to PATH", then run this file again.
echo.
pause
exit /b 1

:setupfailed
echo.
echo Setup failed. Scroll up to see the error.
pause
exit /b 1

rem ---- 2. API key (asked once, saved for your Windows user) ----
:key
if /i "%~1"=="--key" goto askkey
if defined ANTHROPIC_API_KEY goto folder

:askkey
echo.
echo Paste your Claude Console API key (starts with sk-ant-) and press Enter.
echo It is saved for your Windows user, so you only do this once.
echo Right-click pastes in this window.
echo.
set "KEY="
set /p "KEY=API key: "
if "%KEY%"=="" goto nokey
setx ANTHROPIC_API_KEY "%KEY%" >nul
set "ANTHROPIC_API_KEY=%KEY%"
echo Saved. To change it later, run:  start.bat --key
echo.
goto folder

:nokey
echo No key entered. Nothing saved.
pause
exit /b 1

rem ---- 3. Folder to work in, then start ----
:folder
set "WORKDIR=%~1"
if /i "%WORKDIR%"=="--key" set "WORKDIR="
if not "%WORKDIR%"=="" goto run
echo Tip: you can also drag a folder onto this file to open the agent there.
set /p "WORKDIR=Folder for Claude to work in (Enter for C:\): "
if "%WORKDIR%"=="" set "WORKDIR=C:\"

:run
set "WORKDIR=%WORKDIR:"=%"
if not exist "%WORKDIR%\." goto nofolder
rem The trailing \. keeps a path that ends in a backslash from swallowing the closing quote.
".venv\Scripts\python.exe" agent.py "%WORKDIR%\."
if errorlevel 1 pause
exit /b 0

:nofolder
echo That folder does not exist: %WORKDIR%
pause
exit /b 1
