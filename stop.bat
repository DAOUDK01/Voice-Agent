@echo off
title Voice Assistant - Stop
echo.
echo  Stopping the voice assistant...

rem Stop whatever is listening on the app ports (backend 8000, web app 5173)
for %%P in (8000 5173) do (
  for /f "tokens=5" %%I in ('netstat -ano ^| findstr /r /c:":%%P .*LISTENING"') do (
    taskkill /PID %%I /T /F >nul 2>nul && echo    stopped process %%I on port %%P
  )
)
rem Close the launcher's server windows if they are still open
taskkill /FI "WINDOWTITLE eq VoiceAssistant API*" /T /F >nul 2>nul
taskkill /FI "WINDOWTITLE eq VoiceAssistant Web*" /T /F >nul 2>nul

echo  Done.
if not defined NO_PAUSE ping -n 4 127.0.0.1 >nul
