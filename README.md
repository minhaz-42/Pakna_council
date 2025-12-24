# Pakna Council
“AI Council platform for collaborative governance”

## Architecture

- **Backend:** Django views serve the governance metadata (health check, pillars) while remaining ready for ORM-driven proposals, cycles, and comment streams.
- **Frontend:** Vite + React render the portal experience, with a bold hero, signal cards, and pillar storytelling that can eventually fetch live council data.

## Getting started

1. `cd backend`, create and activate a Python 3.11+ venv, then `pip install -r requirements.txt`.
2. Run `python manage.py runserver` to start the Django API on `http://127.0.0.1:8000/`.
3. `cd frontend`, run `npm install` and `npm run dev` to launch the React shell at `http://127.0.0.1:5173/`.
