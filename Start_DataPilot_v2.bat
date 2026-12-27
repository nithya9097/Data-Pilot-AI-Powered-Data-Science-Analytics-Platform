@echo off
setlocal
cd /d "%~dp0"
if exist ".venv2\Scripts\python.exe" goto setup
echo Preparing a separate DataPilot 2 environment...
where py >nul 2>nul
if errorlevel 1 goto pythonpath
py -3.12 -m venv .venv2 2>nul
if not errorlevel 1 goto setup
py -3 -m venv .venv2
if not errorlevel 1 goto setup
:pythonpath
python -m venv .venv2
if errorlevel 1 goto failed
:setup
if exist ".venv2\phase1-installed" goto frontend
echo Downloading Python dependencies for the first launch...
".venv2\Scripts\python.exe" -m pip install --upgrade pip
".venv2\Scripts\python.exe" -m pip install -r backend\requirements.txt
if errorlevel 1 goto failed
echo ready>".venv2\phase1-installed"
:frontend
if exist "frontend\dist\index.html" goto run
echo Building the dashboard from source. Node.js 22.12+ and npm are required for this step.
pushd frontend
call npm ci
if errorlevel 1 goto buildfail
call npm run build
if errorlevel 1 goto buildfail
popd
:run
echo Visit http://127.0.0.1:8765/studio/ and keep this window open.
".venv2\Scripts\python.exe" run_v2.py
if errorlevel 1 goto failed
exit /b 0
:buildfail
popd
:failed
echo Check the error above. See PHASE1.md for setup help.
pause
exit /b 1
