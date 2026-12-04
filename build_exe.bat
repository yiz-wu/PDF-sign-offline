@echo off
rem Crea dist\PDF-Sign-Offline.exe: un solo file, si avvia senza installare nulla.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv || goto :errore
)
".venv\Scripts\python.exe" -m pip install --quiet -r requirements.txt pyinstaller || goto :errore
".venv\Scripts\python.exe" build_exe.py || goto :errore
exit /b 0

:errore
echo.
echo Creazione dell'exe non riuscita.
pause
