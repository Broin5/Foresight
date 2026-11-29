@echo off
rem Foresight: double-click to start. The first run installs everything into .venv.
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto install
echo First start: setting up. This takes a few minutes.
py -3 -m venv .venv 2>nul
if not exist ".venv\Scripts\python.exe" python -m venv .venv
if not exist ".venv\Scripts\python.exe" goto nopython
:install
.venv\Scripts\python.exe -m pip install -q --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto failed
echo Starting Foresight. It opens in your browser. Close this window to stop it.
.venv\Scripts\python.exe -m streamlit run app.py --server.address localhost --server.showEmailPrompt false --browser.gatherUsageStats false
pause
exit /b 0
:nopython
echo Python is needed. Install it from https://www.python.org/downloads/ and run this file again.
pause
exit /b 1
:failed
echo Installing the packages failed. See the messages above.
pause
exit /b 1
