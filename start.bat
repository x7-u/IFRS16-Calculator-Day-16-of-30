@echo off
REM Day 16. Document. IFRS 16 lease calculator. Port 1016.

setlocal
cd /d "%~dp0"

if not exist "..\.venv\Scripts\python.exe" (
    echo ERROR: virtual environment not found at ..\.venv\
    echo First-time setup ^(from project root^):
    echo   python -m venv .venv
    echo   .venv\Scripts\python.exe -m pip install -r requirements.txt
    echo   copy .env.example .env
    pause ^& exit /b 1
)
if not exist "server.py" ( echo ERROR: server.py not found. ^& pause ^& exit /b 1 )

set "PORT=%~1"
if "%PORT%"=="" set "PORT=1016"

powershell -NoProfile -Command "if (Get-NetTCPConnection -LocalPort %PORT% -State Listen -ErrorAction SilentlyContinue) { exit 1 } else { exit 0 }"
if errorlevel 1 (
    echo NOTICE: port %PORT% in use, trying 1116, 1216, 1316...
    for %%P in (1116 1216 1316) do (
        powershell -NoProfile -Command "if (Get-NetTCPConnection -LocalPort %%P -State Listen -ErrorAction SilentlyContinue) { exit 1 } else { exit 0 }"
        if not errorlevel 1 ( set "PORT=%%P" ^& goto :got )
    )
    echo ERROR: no fallback port free.
    pause ^& exit /b 1
)
:got

start "" /b powershell -NoProfile -WindowStyle Hidden -Command ^
    "Start-Sleep -Seconds 2; Start-Process 'http://127.0.0.1:%PORT%/'"

echo.
echo Starting Day 16 Document. IFRS 16 calculator on port %PORT% ...
echo Local URL: http://127.0.0.1:%PORT%/

set "PYTHONIOENCODING=utf-8"
"..\.venv\Scripts\python.exe" "server.py" --port %PORT%

endlocal
