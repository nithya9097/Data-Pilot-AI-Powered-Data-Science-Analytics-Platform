@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto dependencies
echo Creating DataPilot's local Python environment...
where py >nul 2>nul
if errorlevel 1 goto pythonpath
py -3.12 -m venv .venv 2>nul
if not errorlevel 1 goto dependencies
py -3 -m venv .venv
if not errorlevel 1 goto dependencies
:pythonpath
python -m venv .venv
if errorlevel 1 goto failed
:dependencies
if exist ".venv\datapilot-installed" goto run
echo Installing packages. Internet access is needed on the first run.
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r backend\requirements.txt
if errorlevel 1 goto failed
echo ready>".venv\datapilot-installed"
:run
echo Open http://127.0.0.1:8765 and keep this window open. Press Ctrl+C to stop.
".venv\Scripts\python.exe" -m backend.app.main
if errorlevel 1 goto failed
exit /b 0
:failed
echo Setup or startup failed. Check the error above and the README. Try 64-bit Python 3.12.
pause
exit /b 1
