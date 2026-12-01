@echo off
cd /d "%~dp0"

if not exist ".venv" (
    echo First-time setup: creating environment and installing libraries...
    python -m venv .venv
    call .venv\Scripts\activate.bat
    pip install -r requirements.txt
) else (
    call .venv\Scripts\activate.bat
)

echo Launching Chrome in Debug Mode...
start "" "C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222 --user-data-dir="%TEMP%\chrome-topease"

echo Starting Topease Extractor...
streamlit run app.py
pause