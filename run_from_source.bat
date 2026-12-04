@echo off
rem Runs PDF Sign Offline from source. The first run creates a Python environment
rem and installs the libraries (requires Python 3.10+ from https://www.python.org).
rem You can also drag a PDF onto this file to open it directly.
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    echo First run: setting up...
    python -m venv .venv || goto :error
    ".venv\Scripts\python.exe" -m pip install --quiet -r requirements.txt || goto :error
)
if not exist "pen.cur" ".venv\Scripts\python.exe" make_assets.py
start "" ".venv\Scripts\pythonw.exe" "pdf_sign_offline.py" %*
exit /b 0

:error
echo.
echo Setup failed: Python 3 must be installed (https://www.python.org).
pause
