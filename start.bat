@echo off
setlocal EnableDelayedExpansion
title Voice Assistant - Launcher
cd /d "%~dp0"

rem ---------------------------------------------------------------------------
rem  One-click launcher
rem    start.bat           start the app (creates demo accounts on first run)
rem    start.bat --reset   reset ONLY the synthetic demo accounts, then start
rem ---------------------------------------------------------------------------

echo.
echo  ===============================================================
echo    AI Voice Assisstant For Automated Customer Support
echo    Using Intelligent Decision Making
echo  ===============================================================
echo.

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
  echo  [1/5] Creating Python environment ^(first run only^)...
  python -m venv "backend\.venv" || goto :fail
  "backend\.venv\Scripts\python.exe" -m pip install --upgrade pip >nul
  echo  [1/5] Installing backend packages, this can take several minutes...
  "backend\.venv\Scripts\python.exe" -m pip install -r "backend\requirements.txt" || goto :fail
) else (
  echo  [1/5] Python environment ready
)

if not exist "frontend\node_modules" (
  echo  [2/5] Installing frontend packages ^(first run only^)...
  pushd frontend
  call npm install --no-audit --no-fund || (popd & goto :fail)
  popd
) else (
  echo  [2/5] Frontend packages ready
)

if not exist "backend\.env" if exist "backend\.env.example" (
  copy /y "backend\.env.example" "backend\.env" >nul
  echo        Created backend\.env from the example
)

rem ---- 3. database + demo accounts ------------------------------------------
pushd backend
if /i "%~1"=="--reset" (
  echo  [3/5] Resetting synthetic demo accounts...
  ".venv\Scripts\python.exe" manage.py reset-demo >nul || (popd & goto :fail)
) else (
  echo  [3/5] Preparing database and demo accounts...
  ".venv\Scripts\python.exe" manage.py seed-demo >nul || (popd & goto :fail)
)
popd

rem ---- 4. start servers (reuse them if already running) ----------------------
netstat -ano | findstr /r /c:":8000 .*LISTENING" >nul
if errorlevel 1 (
  echo  [4/5] Starting backend API on port 8000...
  start "VoiceAssistant API" /min /D "%~dp0backend" cmd /k ".venv\Scripts\python.exe manage.py run --port 8000"
) else (
  echo  [4/5] Backend already running on port 8000
)

netstat -ano | findstr /r /c:":5173 .*LISTENING" >nul
if errorlevel 1 (
  echo  [5/5] Starting web app on port 5173...
  start "VoiceAssistant Web" /min /D "%~dp0frontend" cmd /k "npm run dev -- --host 127.0.0.1 --port 5173 --strictPort"
) else (
  echo  [5/5] Web app already running on port 5173
)

echo.
echo  Waiting for the app to come up (first start loads the embedding model)...
set /a TRIES=0
:wait_api
curl -s -o nul -f http://127.0.0.1:8000/api/health && goto :wait_web
set /a TRIES+=1
if !TRIES! gtr 180 (
  echo  [X] The backend did not start. Check the "VoiceAssistant API" window for errors.
  goto :fail
)
ping -n 2 127.0.0.1 >nul
goto :wait_api

:wait_web
curl -s -o nul http://127.0.0.1:5173/ && goto :ready
set /a TRIES+=1
if !TRIES! gtr 240 (
  echo  [X] The web app did not start. Check the "VoiceAssistant Web" window for errors.
  goto :fail
)
ping -n 2 127.0.0.1 >nul
goto :wait_web

:ready
echo.
echo  ===============================================================
echo    App is running:  http://localhost:5173/
echo  ---------------------------------------------------------------
echo    Test logins (phone number + password, synthetic sandbox data)
echo      Customer  0300-1234567   Customer@2026   (Rs 750, has package)
echo      Customer  0301-1234567   Customer@2026   (Rs 45, low balance)
echo      Customer  0302-1234567   Customer@2026   (Rs 3,000)
echo      Agent     0300-0000011   Agent@2026      (Billing)
echo      Agent     0300-0000012   Agent@2026      (Technical)
echo      Agent     0300-0000013   Agent@2026      (SIM ^& Security)
echo      Agent     0300-0000014   Agent@2026      (General)
echo      Admin     0300-0000001   Admin@2026
echo  ---------------------------------------------------------------
echo    Use Chrome or Edge and allow the microphone for voice calls.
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
