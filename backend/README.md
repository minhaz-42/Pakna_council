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

## Deep reasoning (Devstral) configuration

The Math Council supports an optional Devstral final synthesizer for deeper reasoning. This is disabled by default due to memory constraints on small machines. Use the following env vars to enable/configure:

- `PAKNA_MATH_COUNCIL_DEVSTRAL` — (optional) The Ollama model tag to use for Devstral (e.g., `devstral:latest`). If unset, Devstral will only be used when present in `PAKNA_MATH_COUNCIL_MODELS`.
- `PAKNA_DEVSTRAL_NUM_PREDICT` — (optional) Token budget for Devstral (default: min(PAKNA_NUM_PREDICT_FINAL, 1024)).
- `PAKNA_DEVSTRAL_TIMEOUT_SECONDS` — (optional) Overall timeout for Devstral synthesis in seconds (default: 180).
- `PAKNA_FINAL_TIMEOUT_SECONDS` — (optional) Global final-synthesis timeout; set to `0` to disable (default: 120).

Behavior:
- When the client requests `deepReasoning=true` for a Math Council run, the server will attempt to run Devstral sequentially (after all parallel models finish) if Devstral is configured and sufficient memory is available.
- If memory is low or Devstral fails/times out, the server emits a `warning` or `synth_error` SSE event and falls back to the fast synthesizer (SmoLLM2 or configured final model).
- The frontend listens for `warning` and `synth_error` events and shows user-facing messages when deep reasoning is unavailable or fails.
