@echo off
setlocal
cd /d "%~dp0"

docker info >nul 2>&1
if errorlevel 1 (
    echo Docker is not running. Start Docker Desktop, wait for it to finish loading, then run this again.
    pause
    exit /b 1
)

echo Building and starting PrismBI. The first run can take a few minutes...
docker compose up -d --build --wait
if errorlevel 1 (
    echo.
    echo PrismBI did not start cleanly. Check the log with:  docker compose logs backend
    pause
    exit /b 1
)

echo.
echo PrismBI is running at http://localhost
start "" http://localhost
pause
