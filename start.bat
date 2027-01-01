@echo off
cd /d "%~dp0"
echo Starte SpicyStoriesAI...
if not exist venv (
    echo Virtuelle Umgebung wird erstellt...
    python -m venv venv
)
call venv\Scripts\activate
if not exist .env (
    echo .env nicht gefunden. Kopiere .env.example...
    copy .env.example .env
    echo Bitte trage deinen RUNPOD_API_KEY in die .env ein und starte erneut.
    pause
    exit /b
)
pip install -r requirements.txt -q
echo.
echo App startet auf http://127.0.0.1:8000
echo Druecke STRG+C zum Beenden.
echo.
uvicorn app.main:app --reload
pause
