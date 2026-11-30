@echo off
setlocal
cd /d "%~dp0"

rem Windows Store node stub (App Execution Alias) lives in WindowsApps.
rem where finds it but invoking it opens the Store instead of running Node; reject it.
set "NODE_PATH="
for /f "usebackq delims=" %%N in (`where node 2^>nul`) do (
  if not defined NODE_PATH set "NODE_PATH=%%N"
)
if not defined NODE_PATH (
  echo [Prophex] Node.js was not found in PATH.
  echo [Prophex] Install Node.js, then run this script again.
  set "EXITCODE=1"
  goto finish
)
echo "%NODE_PATH%" | findstr /i "WindowsApps" >nul
if not errorlevel 1 (
  echo [Prophex] Detected Windows Store Node.js stub, which cannot run Prophex.
  echo [Prophex] Install the real Node.js from nodejs.org, then run this script again.
  set "EXITCODE=1"
  goto finish
)

echo [Prophex] Starting managed local runtime...
node "%~dp0scripts\runtime\managed_runtime.mjs" local:start %*
set "EXITCODE=%ERRORLEVEL%"

if "%EXITCODE%"=="0" (
  echo.
  echo [Prophex] Started. The Web UI URL is printed above.
) else (
  echo.
  echo [Prophex] Startup failed.
  echo [Prophex] Logs: .runtime\local-state\gateway-stdout.log
)

:finish
if not defined PROPHEX_NO_PAUSE pause
exit /b %EXITCODE%
