@echo off
setlocal EnableDelayedExpansion
title VoiceDesk AI - Launcher
cd /d "%~dp0"

rem ---------------------------------------------------------------------------
rem  VoiceDesk AI - one-click launcher
rem    start.bat          start the app
rem    start.bat --demo   start with two weeks of demo conversations (analytics)
rem ---------------------------------------------------------------------------

echo.
echo  ===============================================================
echo    VoiceDesk AI - Voice Assistant for Customer Support
echo  ===============================================================
echo.

if /i "%~1"=="--demo" set "SEED_DEMO_DATA=1"

rem ---- 1. prerequisites ------------------------------------------------------
where python >nul 2>nul || (
  echo  [X] Python was not found. Install Python 3.10+ from https://www.python.org/downloads/
  echo      and tick "Add python.exe to PATH" during setup.
  goto :fail
)
where npm >nul 2>nul || (
  echo  [X] Node.js was not found. Install Node.js 18+ from https://nodejs.org/
  goto :fail
)

rem ---- 2. first-run setup ----------------------------------------------------
if not exist "backend\.venv\Scripts\python.exe" (
  echo  [1/4] Creating Python environment ^(first run only^)...
  python -m venv "backend\.venv" || goto :fail
  "backend\.venv\Scripts\python.exe" -m pip install --upgrade pip >nul
  echo  [1/4] Installing backend packages, this can take a few minutes...
  "backend\.venv\Scripts\python.exe" -m pip install -r "backend\requirements.txt" || goto :fail
) else (
  echo  [1/4] Python environment ready
)

if not exist "frontend\node_modules" (
  echo  [2/4] Installing frontend packages ^(first run only^)...
  pushd frontend
  call npm install --no-audit --no-fund || (popd & goto :fail)
  popd
) else (
  echo  [2/4] Frontend packages ready
)

if not exist "backend\.env" if exist "backend\.env.example" (
  copy /y "backend\.env.example" "backend\.env" >nul
  echo        Created backend\.env from the example ^(add API keys there if you have them^)
)

rem ---- 3. admin credentials (backend\.env is the source of truth) -------------
set "ADMIN_USER=admin"
set "ADMIN_PASS=admin123"
if exist "backend\.env" (
  for /f "usebackq eol=# tokens=1,* delims==" %%A in ("backend\.env") do (
    if /i "%%A"=="ADMIN_USERNAME" if not "%%B"=="" set "ADMIN_USER=%%B"
    if /i "%%A"=="ADMIN_PASSWORD" if not "%%B"=="" set "ADMIN_PASS=%%B"
  )
)

rem ---- 4. start servers (reuse them if already running) ----------------------
netstat -ano | findstr /r /c:":8000 .*LISTENING" >nul
if errorlevel 1 (
  echo  [3/4] Starting backend API on port 8000...
  start "VoiceDesk API" /min /D "%~dp0backend" cmd /k ".venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000"
) else (
  echo  [3/4] Backend already running on port 8000
)

netstat -ano | findstr /r /c:":5173 .*LISTENING" >nul
if errorlevel 1 (
  echo  [4/4] Starting web app on port 5173...
  start "VoiceDesk Web" /min /D "%~dp0frontend" cmd /k "npm run dev -- --host 127.0.0.1 --port 5173 --strictPort"
) else (
  echo  [4/4] Web app already running on port 5173
)

echo.
echo  Waiting for the app to come up...
set /a TRIES=0
:wait_api
curl -s -o nul http://127.0.0.1:8000/api/health && goto :wait_web
set /a TRIES+=1
if !TRIES! gtr 120 (
  echo  [X] The backend did not start. Check the "VoiceDesk API" window for errors.
  goto :fail
)
ping -n 2 127.0.0.1 >nul
goto :wait_api

:wait_web
curl -s -o nul http://127.0.0.1:5173/ && goto :ready
set /a TRIES+=1
if !TRIES! gtr 150 (
  echo  [X] The web app did not start. Check the "VoiceDesk Web" window for errors.
  goto :fail
)
ping -n 2 127.0.0.1 >nul
goto :wait_web

:ready
echo.
echo  ===============================================================
echo    VoiceDesk AI is running
echo  ---------------------------------------------------------------
echo    Customer voice support : http://localhost:5173/
echo    Admin portal           : http://localhost:5173/admin
echo        Username           : !ADMIN_USER!
echo        Password           : !ADMIN_PASS!
echo    API docs               : http://127.0.0.1:8000/docs
echo  ---------------------------------------------------------------
echo    Tip: use Chrome or Edge for voice and allow the microphone.
echo    To stop the app, run stop.bat
echo  ===============================================================
echo.
if not defined NO_BROWSER start "" "http://localhost:5173/"
if not defined NO_PAUSE (
  echo  Press any key to close this window - the app keeps running.
  pause >nul
)
exit /b 0

:fail
echo.
echo  Startup failed. Fix the problem above and run start.bat again.
if not defined NO_PAUSE pause
exit /b 1
