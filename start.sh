#!/bin/bash
cd "$(dirname "$0")"
echo "Starte SpicyStoriesAI..."
if [ ! -d "venv" ]; then
    echo "Virtuelle Umgebung wird erstellt..."
    python3 -m venv venv
fi
source venv/bin/activate
if [ ! -f ".env" ]; then
    echo ".env nicht gefunden. Kopiere .env.example..."
    cp .env.example .env
    echo "Bitte trage deinen RUNPOD_API_KEY in die .env ein und starte erneut."
    exit 1
fi
pip install -r requirements.txt -q
echo ""
echo "App startet auf http://127.0.0.1:8000"
echo "Drücke STRG+C zum Beenden."
echo ""
uvicorn app.main:app --reload
