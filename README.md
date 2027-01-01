# SpicyStoriesAI

Lokale Python-Web-App (FastAPI) für story-getriebene KI-Kurzfilme mit Fokus auf Charakter-Konsistenz.

## Features
- Detaillierte Charakter-Erstellung (Auswahl + Freitext, Intimbereich, Seed, Referenzbilder)
- Projekte mit Kapiteln
- Locations/Settings
- Storyboard mit modularen Prompts (Deutsch → Englisch)
- Keyframes generieren oder eigene Bilder hochladen
- Review & Freigabe jeder Szene
- Nachträgliches Einfügen und Umsortieren von Clips
- Clip-Bearbeitung (Tempo, Schnitt) via FFmpeg
- Galerie mit Filtern
- Kostenanzeige (geschätzt)
- Negative Prompts, Auflösung, Dauer, Aspect Ratio
- Versionen und Fehlerbehandlung (Retry)

## Start
```bash
pip install -r requirements.txt
cp .env.example .env
# Endpoints in .env oder endpoints.json eintragen
uvicorn app.main:app --reload
```

Öffne http://127.0.0.1:8000

## Tests (ohne API-Kosten)
```bash
pytest tests/ -v
```

Generierung ist im Test-Modus gemockt.
