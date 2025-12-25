# Pakna Council Backend

The backend is powered by Django.

- Serves the built React SPA at `/` (from `frontend/dist`)
- Exposes JSON + SSE APIs under `/api/*`
- Calls local models through Ollama (HTTP)

- **Django foundation:** the project exposes JSON-first routes via plain Django views so you can layer in serializers, permissions, or viewsets later.
- **App organization:** the `app` Django app is the home for the health check and pillar metadata right now, but is ready for proposals, cycles, or decision logs.
- **Future-ready:** middleware, signals, and templating are immediately available for governance audit trails.

## Getting started

1. Create a Python 3.11+ virtual environment (for example `python -m venv .venv`).
2. Activate it and install dependencies: `pip install -r requirements.txt`.
3. Run migrations and start the server.

```bash
python manage.py migrate
python manage.py runserver
```

## Routes

- `GET /` → SPA (requires frontend build)
- `GET /api/health/`
- `GET /api/pillars/`
- `POST /api/chat/` (non-streaming)
- `POST /api/chat/stream/start/` + `GET /api/chat/stream/?id=...` (SSE streaming)
- `POST /api/council/` (non-streaming deliberation)
- `POST /api/council/stream/start/` + `GET /api/council/stream/?id=...` (SSE streaming)

## RAG directory allowlist

Make sure the directory you enter is allowed by the backend (by default it only allows paths under the repo root; see the allowlist logic in `app/views.py`). If you want to index `/path/to/docs` outside the repo, you’ll need to add it to `RAG_ALLOWED_ROOTS` in Django settings.

## Ollama

The backend expects Ollama at `http://127.0.0.1:11434`.

## Evolution ideas

- Hook in Django ORM models to capture councils, reviewers, and comment threads instead of keeping that logic in front-end state.
- Add authentication and permission classes so chairs, domain experts, and community reps see tailored data.
- Introduce Django rest-framework or GraphQL on top of the existing views for richer tooling and discovery.
