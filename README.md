
# Pakna Council

Pakna Council is a local-first, multi-model “AI Council” web app. It runs one or more LLMs via Ollama and provides:

- Parallel model responses (“council members”)
- A synthesized final answer
- Token-by-token streaming (Server-Sent Events / SSE)
- Specialized Math Council with verification
- Optional vision workflows (image + video analysis)
- Optional image generation (Automatic1111 or OpenAI-compatible image backends)
- Video generation jobs with streaming progress
- Optional RAG directory indexing

This repository contains both the Django backend and the React frontend.

## Tech stack

- Backend: Django + Django REST Framework + SimpleJWT
- Frontend: Vite + React + TypeScript + Zustand
- Local inference: Ollama (HTTP)
- Background jobs (optional): Celery + Redis
- Optional image generation: Automatic1111 Stable Diffusion Web UI (or OpenAI Images compatible endpoints)

## Repo layout

```
.
├── backend/                     # Django project
│   ├── app/                     # Main API + SSE endpoints
│   ├── pakna_council_backend/    # Django settings/urls/asgi
│   ├── video_engine/            # Video generation job engine + SSE
│   ├── tests/                   # Backend pytest tests
│   └── requirements.txt
├── frontend/                    # Vite + React SPA
│   ├── src/
│   └── package.json
├── docker-compose.yml           # Redis + optional Celery worker + Django dev web
├── manage.py                    # Wrapper for backend/manage.py
├── scripts/                     # Helper scripts (e.g. pull Ollama models)
└── docs/                        # Additional documentation
```

## Quick start (local dev)

### 0) Prerequisites

- Python 3.11+
- Node.js 18+
- Ollama installed and running

Note: on some macOS setups, use `python3` instead of `python`.

On macOS:

```bash
brew install ollama
brew services start ollama
```

### 1) Backend (Django)

From repo root:

```bash
python3 -m venv .venv
source .venv/bin/activate

pip install -r backend/requirements.txt

python3 manage.py migrate
python3 manage.py runserver
```

Backend: http://127.0.0.1:8000/

Notes:

- `python manage.py ...` works from the repo root (it delegates to `backend/manage.py`).
- Media files (uploads/outputs) are stored under `backend/media/` in development.

### 2) Frontend (Vite)

```bash
npm --prefix frontend install
npm --prefix frontend run dev
```

Frontend: http://127.0.0.1:5173/

The dev server proxies `/api/*` to the backend (see `frontend/vite.config.js`).

### 3) Pull a starter set of Ollama models

```bash
./scripts/pull_ollama_models.sh
```

That script pulls small default models. You can also pull your own, e.g.:

```bash
ollama pull qwen2.5:7b
ollama pull qwen2.5-coder:7b
ollama pull llava:7b      # vision-capable model
```

## Quick start (Docker)

`docker-compose.yml` provides:

- `redis` (required for Celery + SSE pubsub in some job flows)
- `celery_worker` (optional background worker)
- `web` (optional Django dev server container)

From repo root:

```bash
docker compose up
```

Notes:

- Ollama still runs on your host machine by default. If you want Docker containers to reach Ollama, you may need to adjust networking (simplest: keep running backend locally when using Ollama).
- The compose file accepts `RUNPOD_API_URL` / `RUNPOD_API_KEY` for the video engine’s Runpod adapter.

## Core features

### Multi-model Council + streaming

The backend exposes non-streaming and streaming endpoints. Streaming uses SSE.

### Math Council

Math Council is a specialized council flow with configurable model lists and an optional “deep reasoning” final synthesizer.

### Vision

There are two “vision” concepts in this repo:

1) Vision for LLMs (image upload + “vision reasoning” via Ollama vision models)
2) Vision pipeline (video analysis + optional annotated output video)

The video analysis pipeline is optional. If CV dependencies are missing, the vision analysis endpoints return a 503 with an install hint.

### Image generation

Image generation supports:

- Automatic1111 (local Stable Diffusion web UI)
- OpenAI Images API compatible services (configured via env vars)

### Video generation jobs

The `video_engine` app implements job creation + streaming progress via SSE. Jobs can run:

- In a background thread (default)
- Or via Celery (when enabled)

## API endpoints (high level)

All endpoints are served from the Django backend.

### Auth (JWT)

- `POST /api/auth/register/`
- `POST /api/auth/login/`
- `POST /api/auth/logout/`
- `GET /api/auth/me/`
- `PUT /api/auth/profile/`

By default, Django REST Framework is configured with `IsAuthenticated` as the default permission class. Auth endpoints are public; most others require a Bearer token.

### Chat + Council (text)

- `POST /api/chat/` (non-stream)
- `POST /api/chat/stream/start/` → returns `id`
- `GET /api/chat/stream/?id=...` (SSE)

- `POST /api/council/` (non-stream)
- `POST /api/council/stream/start/` → returns `id`
- `GET /api/council/stream/?id=...` (SSE)

### Math Council

- `GET /api/math-council/models/` (server view of configured models)
- `POST /api/math-council/stream/start/` → returns `id`
- `GET /api/math-council/stream/?id=...` (SSE)

### RAG

- `POST /api/rag/index/` (directory indexing; server enforces an allowlist)

### Vision (LLM vision)

- `POST /api/vision/upload/`
- `POST /api/vision/reasoning/start/` → returns `id`
- `GET /api/vision/stream/?id=...` (SSE)

### Vision pipeline (video analysis)

- `POST /api/vision/analyze/start/` (multipart upload)
- `GET /api/vision/analyze/status/?job_id=...` (SSE)
- `GET /api/vision/analyze/result/?job_id=...`

### Video engine

Mounted under `/api/video/`:

- `POST /api/video/start/` → returns `job_id`
- `GET /api/video/stream/?id=...` (SSE)
- `GET /api/video/status/?id=...`
- `GET /api/video/stream_async/?id=...` (alt async streaming)

## SSE streaming pattern (important)

Most streaming flows use a two-step pattern:

1) Authenticated `POST .../stream/start/` creates a server-side request record and returns an `id`.
2) Client opens `EventSource` to `GET .../stream/?id=...`.

This avoids the browser limitation that `EventSource` cannot set custom headers (like `Authorization`).

## Configuration

### Django settings (development defaults)

Development settings live in `backend/pakna_council_backend/settings.py`. Notable defaults:

- SQLite DB at `backend/db.sqlite3`
- Media files under `backend/media/`
- Upload limits increased to 50MB for vision/image payloads
- RAG allowlist (`RAG_ALLOWED_ROOTS`) includes the repo root and `~/Desktop` by default

### Environment variables

This is a practical list of env vars used by the codebase.

#### Ollama + startup diagnostics

- `PAKNA_STARTUP_DIAGNOSTICS` (default `1`) – print startup checks
- `PAKNA_OLLAMA_STARTUP_TIMEOUT_S` (default `6`)
- `PAKNA_OLLAMA_STARTUP_RETRIES` (default `3`)

The main backend currently targets Ollama at `http://127.0.0.1:11434` (see `backend/app/views.py`).

#### Token budgets (Ollama num_predict)

- `PAKNA_NUM_PREDICT` (default `4096`)
- `PAKNA_NUM_PREDICT_ANSWER`
- `PAKNA_NUM_PREDICT_CRITIQUE`
- `PAKNA_NUM_PREDICT_FINAL`
- `PAKNA_NUM_PREDICT_COMPRESS` (default `256`, max `2048`)

#### Math Council model configuration

- `PAKNA_MATH_COUNCIL_MODELS` – JSON array or comma-separated list of model tags
- `PAKNA_MATH_COUNCIL_FINAL_MODEL` – optional final synthesizer model

Optional deep reasoning synthesizer:

- `PAKNA_MATH_COUNCIL_DEVSTRAL` – model tag for the deep reasoning step
- `PAKNA_DEVSTRAL_NUM_PREDICT`
- `PAKNA_DEVSTRAL_TIMEOUT_SECONDS` (default `180`)
- `PAKNA_FINAL_TIMEOUT_SECONDS` (default `120`, set `0` to disable)
- `PAKNA_DEVSTRAL_MIN_FREE_MEM_MB` (default `2800`)

#### Image generation backends

- `PAKNA_IMAGE_GEN_BACKEND` (default `a1111`, options `a1111|disabled`)

Automatic1111:

- `PAKNA_A1111_BASE_URL` (default `http://127.0.0.1:7860`)
- `PAKNA_A1111_AUTOSTART` (set `1` to allow backend to try launching A1111)
- `PAKNA_A1111_WEBUI_DIR` (path to your `stable-diffusion-webui` folder)
- `PAKNA_A1111_START_ARGS` (default `--api`)
- `PAKNA_A1111_START_WAIT_S` (default `30`)
- `PAKNA_A1111_LOG_FILE`
- `PAKNA_A1111_PYTHON_CMD` (override python executable)

OpenAI Images API compatible endpoints:

- `PAKNA_Z_IMAGE_TURBO_URL` / `PAKNA_Z_IMAGE_TURBO_API_KEY`
- `PAKNA_OVIS_IMAGE_7B_URL` / `PAKNA_OVIS_IMAGE_7B_API_KEY`

Image prompt compression (uses Ollama):

- `PAKNA_IMAGE_PROMPT_COMPRESS` (default enabled)
- `PAKNA_IMAGE_PROMPT_COMPRESS_MODEL` (default `tinyllama:1.1b`)

Other:

- `PAKNA_IMAGE_MODEL_MAP` – JSON mapping of “logical” SD model ids → checkpoint filenames
- `PAKNA_IMAGE_COUNCIL_SD_MODEL` (default `stable-diffusion:xl`)
- `PAKNA_IMAGE_COUNCIL_JUDGE_MODEL` (optional vision judge model)

#### Video engine

General:

- `VIDEO_BACKEND` (default varies; commonly `frames` or `runpod`)
- `VIDEO_USE_CELERY` (default `false`)

If using the `frames` backend with A1111 integration:

- `VIDEO_FRAMES_REQUIRE_A1111`
- `VIDEO_FRAMES_DISABLE_A1111`

If using the `runpod` backend:

- `RUNPOD_API_URL` (submit endpoint)
- `RUNPOD_STATUS_URL` (status polling base)
- `RUNPOD_API_KEY`

Simulator:

- `PAKNA_SIMULATOR_VIDEO_URL` (sample URL for local simulation)

Ollama (video engine module):

- `OLLAMA_URL` (default `http://localhost:11434/api/generate`)

#### Redis/Celery

- `REDIS_URL` (default `redis://localhost:6379/0`)
- `CELERY_BROKER_URL` (defaults to `REDIS_URL`)
- `CELERY_RESULT_BACKEND` (defaults to `REDIS_URL`)

## Enabling the video analysis pipeline (optional)

The video analysis endpoints are registered regardless, but the heavy CV dependencies are optional.

Install the CV stack (in your venv):

```bash
pip install opencv-python ultralytics torch torchvision numpy
```

If you don’t want vision features, you can skip that install. The endpoints will return a 503 with a helpful message.

## Production build (serve SPA from Django)

Build the frontend:

```bash
npm --prefix frontend run build
```

Django serves the SPA and asset routes via the catch-all routes in `backend/app/urls.py`. For a real deployment you’ll typically also run:

```bash
python3 manage.py collectstatic
```

## Tests

Backend tests (pytest):

```bash
cd backend
pytest -q
```

Vision tests may be skipped automatically if optional dependencies are not installed.

Frontend tests (Playwright):

```bash
npm --prefix frontend run test:e2e
```

## Troubleshooting

### Ollama unreachable / no models

- Start Ollama: `brew services start ollama` (macOS) or `ollama serve`
- Verify it’s reachable: open http://127.0.0.1:11434/api/tags
- Pull a model: `ollama pull <model>`

### SSE doesn’t authenticate

Make sure you’re using the `.../stream/start/` + `.../stream/?id=...` pattern. Browsers can’t set `Authorization` headers on `EventSource`.

### Vision analyze endpoints return 503

Install optional dependencies:

```bash
pip install opencv-python ultralytics torch torchvision numpy
```

### Celery worker isn’t processing jobs

- Ensure Redis is running and `REDIS_URL` points to it
- Start a worker (local): `celery -A pakna_council_backend worker -l info` (run from `backend/`)

## Further docs

- `docs/VISION_QUICK_START.md`
- `docs/VISION_PIPELINE.md`
- `docs/DEPLOYMENT_CHECKLIST.md`
- `docs/IMPLEMENTATION_SUMMARY.md`
- `docs/ui-architecture.md`

--

## Development & testing

Install dependencies and run checks:

```bash
# backend
pip install -r backend/requirements.txt
python manage.py check
python manage.py test

# frontend
npm --prefix frontend install
npx tsc --noEmit
npm --prefix frontend run build
```

End-to-end:

```bash
npx playwright test
```

--

## Troubleshooting & common fixes

- Port in use when running Django: find process with `lsof -i :8000` or start on another port: `python manage.py runserver 8001`.
- Ollama unreachable: check service status (`ollama status` / `brew services list`) and ensure `OLLAMA_BASE_URL` is correct.
- Large model memory issues: reduce parallel models or use smaller ones. The math council config is adjustable in `backend/app/math_council_config.py`.
- SSE auth: since EventSource cannot set headers, use `stream/start` to produce a server-verified id or authenticate via cookies.

### Vision & Video Analysis

#### Webcam Support
- Automatically detects available camera devices (0-9)
- Supports both built-in laptop cameras and external USB cameras
- Falls back to next available camera if one is disconnected
- Configurable capture duration and target FPS

#### Frame Extraction
- Robust frame extraction with retry logic for both file uploads and webcam
- Codec detection and error diagnostics
- Supports max duration limits to prevent excessive memory usage
- Detailed logging for troubleshooting

#### Common Issues
- **"Camera not responding"**: Check if camera is connected and not in use by another application
- **"No frames extracted"**: Verify video codec is supported (H.264, H.265, etc.) or check camera permissions
- **Webcam lag**: Reduce target FPS or max duration in job parameters

--

## Contributing & developer checklist

- Fork → feature branch → PR. Include tests and update docs.
- Suggested linters/formatters: ESLint + Prettier (frontend), Black + Flake8 (Python).
- When changing models or DB schema, add migrations (`python manage.py makemigrations`) and document them in the PR.

Quick checklist:

- [ ] Install Python & Node prerequisites
- [ ] Create virtualenv and `pip install -r backend/requirements.txt`
- [ ] `npm --prefix frontend install`
- [ ] Pull Ollama models (`./scripts/pull_ollama_models.sh`)
- [ ] Run DB migrations
- [ ] Start backend and frontend dev servers

--

## License & acknowledgements

MIT — see `LICENSE`. Built with Ollama, Django, React, Vite, and many OSS projects.

--

If you want, I can add a CI example (GitHub Actions), an SSE auth playbook, or an architecture diagram next — which would you prefer?

- `PAKNA_MATH_COUNCIL_MODELS`: Comma-separated list or JSON array of model tags
- `PAKNA_MATH_COUNCIL_FINAL_MODEL`: Model to use for final synthesis
- `PAKNA_IMAGE_GEN_BACKEND`: Image generation backend (default: `a1111`)
- `PAKNA_A1111_BASE_URL`: Automatic1111 API URL (default: `http://127.0.0.1:7860`)

## Development

### Frontend Dev Server (Optional)

For hot reload during development:

```bash
npm --prefix frontend run dev
```

Frontend dev server runs at: `http://127.0.0.1:5173/`

### API Endpoints

#### Health Check
```
GET /api/health/
```

#### Streaming Council (General)
```
POST /api/council/
```

#### Streaming Math Council
```
POST /api/math-council/
```

#### Image Generation
```
POST /api/image/generate/
```

## Models

### Current Math Council Models

1. **Mathstral 7B**: Specialized math reasoning model
2. **Qwen2.5 Coder 7B**: Excellent for coding and technical problems
3. **Llama3.2 1B**: Fast, general-purpose model
4. **Gemma2 2B**: Efficient reasoning model
5. **Qwen2.5 1.5B**: Lightweight and quick responses

### Token Limits

All models are configured with 2048 tokens max generation to ensure complete responses.

## Troubleshooting

### Ollama Connection Issues

```bash
# Check if Ollama is running
brew services list | grep ollama

# Start Ollama
brew services start ollama

# Test connection
curl http://127.0.0.1:11434/api/tags
```

### Model Crashes (HTTP 500)

If a model consistently crashes, it may be too large for your system. Remove it from the council configuration and use smaller models.

### Frontend Build Issues

```bash
# Clear node_modules and reinstall
rm -rf frontend/node_modules
npm --prefix frontend install
npm --prefix frontend run build
```

## Contributing

1. Fork the repository
2. Create a feature branch
3. Make your changes
4. Test thoroughlu
5. Submit a pull request

## License

MIT License - See LICENSE file for details

## Acknowledgments

- Built with [Ollama](https://ollama.ai/) for local model inference
- Frontend powered by [Vite](https://vitejs.dev/) and [React](https://react.dev/)
- Backend powered by [Django](https://www.djangoproject.com/)
