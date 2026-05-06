@echo off
setlocal

set "REPO_DIR=%~dp0"
if "%REPO_DIR:~-1%"=="\" set "REPO_DIR=%REPO_DIR:~0,-1%"

set "HOST=127.0.0.1"
set "PORT=8501"
if not "%~1"=="" set "PORT=%~1"

cd /d "%REPO_DIR%" || (
  echo Failed to change directory to "%REPO_DIR%".
  exit /b 1
)

where python >nul 2>nul || (
  echo Python was not found on PATH.
  exit /b 1
)

set "STREAMLIT_BROWSER_GATHER_USAGE_STATS=false"
set "STREAMLIT_SERVER_HEADLESS=true"

echo Starting AIInvestment UI...
echo Repo : %REPO_DIR%
echo URL  : http://%HOST%:%PORT%
echo.
echo Close this window or press Ctrl+C to stop the UI.
echo.

(echo.) | python -m streamlit run "%REPO_DIR%\src\ui\app.py" --server.address %HOST% --server.port %PORT%

endlocal
