# Pakna Council

Pakna Council is a web-based multi-model "AI Council" that runs local models via Ollama. Get diverse perspectives from multiple AI models working together to solve problems.

## Features

- **Multi-Model Council**: Run multiple AI models in parallel and synthesize their answers
- **Real-time Streaming**: Token-by-token streaming responses like ChatGPT (SSE)
- **Dual Council Types**: 
  - **General Council**: For general questions and discussions
  - **Math Council**: Specialized for math and coding problems
- **Vision Support**: Image upload + live webcam capture with motion detection (requires vision model)
- **Video Generation**: Generate AI videos from text prompts with streaming progress
- **Image Generation**: Stable Diffusion via local Automatic1111 server (SSE progress)
- **RAG Directory Indexing**: Optional document indexing for context-aware responses

## Tech Stack

- **Backend**: Django (REST API + SSE streaming)
- **Frontend**: Vite + React + TypeScript + Zustand
- **Local Inference**: Ollama (HTTP API)
- **Optional Image Backend**: Automatic1111 Stable Diffusion Web UI

## Project Structure

```
pakna_council/
├── backend/                 # Django backend
│   ├── app/                # Main application
│   │   ├── views.py       # API endpoints
│   │   ├── models.py      # Database models
│   │   └── math_council_config.py  # Math council configuration
│   ├── pakna_council_backend/  # Django project settings
│   └── requirements.txt   # Python dependencies
├── frontend/              # React frontend
│   ├── src/
│   │   ├── components/   # React components
│   │   ├── store/        # Zustand state management
│   │   └── services/     # API services
│   └── dist/             # Production build (served by Django)
├── models/ollama/        # Ollama model definitions
├── scripts/              # Utility scripts
└── docs/                 # Documentation
```

## Prerequisites

- **Python 3.11+**
- **Node.js 18+**
- **Ollama** installed and running

### Install Ollama (macOS)

```bash
brew install ollama
brew services start ollama
```

### Optional: Automatic1111 for Image Generation

Install and run with `--api` flag enabled.

## Quick Start

### 1. Clone and Setup Backend

```bash
# Create virtual environment
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate

# Install dependencies
pip install -r backend/requirements.txt

# Run migrations
python manage.py migrate

# Start Django server
python manage.py runserver
```

Backend runs at: `http://127.0.0.1:8000/`

### 2. Build Frontend

```bash
# Install dependencies
npm --prefix frontend install

# Build for production
npm --prefix frontend run build
```

The Django backend will serve the built app from `frontend/dist`.

### 3. Pull Ollama Models

#### For General Council:
```bash
./scripts/pull_ollama_models.sh
```

This pulls:
# Pakna Council

Pakna Council is a local-first, multi-model "AI Council" that runs one or more LLMs (via Ollama) to provide parallel perspectives and a synthesized response. The project combines streaming token outputs (SSE), vision inputs, optional image generation, and RAG indexing to create context-aware, interactive sessions.

--

## Highlights

- Multi-model deliberation and synthesis
- Token-level streaming responses (SSE)
- Math Council: reproducible math reasoning + verification
- Vision features: image uploads & live camera motion prompts (vision-capable models required)
- Optional local image generation via Automatic1111 (SSE progress events)
- RAG: local document indexing for improved context

--

## Table of contents
1. [Quick start](#quick-start)
2. [Architecture overview](#architecture-overview)
3. [Configuration & env vars](#configuration--env-vars)
4. [API reference (high level)](#api-reference-high-level)
5. [Streaming (SSE) details](#streaming-sse-details)
6. [Auth & security notes](#auth--security-notes)
7. [Development & testing](#development--testing)
8. [Troubleshooting](#troubleshooting)
9. [Contributing & checklist](#contributing--checklist)

--

## Quick start

Prereqs: Python 3.11+, Node.js 18+, Ollama installed and running. Optional: Automatic1111 for image generation.

Backend (from repo root):

```bash
# create & activate venv
python -m venv .venv
source .venv/bin/activate

# install python deps
pip install -r backend/requirements.txt

# apply migrations
cd backend
python manage.py migrate

# run dev server (default 127.0.0.1:8000)
python manage.py runserver
```

Frontend (dev):

```bash
npm --prefix frontend install
npm --prefix frontend run dev    # http://127.0.0.1:5173
```

Frontend (build):

```bash
npm --prefix frontend run build
# built assets are placed in frontend/dist and served by Django when configured
```

Pull recommended Ollama models (helper script included):

```bash
./scripts/pull_ollama_models.sh
# or pull specific models, e.g.:
ollama pull mathstral:7b
ollama pull qwen2.5-coder:7b
ollama pull llava:7b  # vision model
```

--

## Architecture overview

- Backend: Django app under `backend/` exposing JSON APIs and StreamingHttpResponse-based SSE endpoints. Key code: `backend/app/views.py`, `backend/app/models.py`.
- Frontend: React + Vite app under `frontend/` using Zustand for state at `frontend/src/store/councilStore.ts` and service wrappers under `frontend/src/services/`.
- Local model runtime: Ollama (default `http://127.0.0.1:11434`). Optional Automatic1111 for image generation (`PAKNA_IMAGE_GEN_BACKEND=a1111`).

--

## Configuration & env vars

Notable environment variables used by the backend (defaults and more are implemented in `backend/app/views.py` and `backend/app/math_council_config.py`):

- `PAKNA_MATH_COUNCIL_MODELS` — JSON array or comma-separated model tags used by Math Council
- `PAKNA_MATH_COUNCIL_FINAL_MODEL` — optional final model used for deep reasoning
- `PAKNA_IMAGE_GEN_BACKEND` — `a1111` or `disabled` (default: `a1111`)
- `PAKNA_A1111_BASE_URL` — Automatic1111 URL (default: `http://127.0.0.1:7860`)
- `PAKNA_A1111_AUTOSTART` — enable autostart for A1111 when available
- `PAKNA_NUM_PREDICT*` — token budgets (see `backend/app/views.py` for names and defaults)

Also check `backend/pakna_council_backend/settings.py` for RAG allowlist defaults and JWT token lifetimes (`SIMPLE_JWT`).

--

## API Reference (high level)

Auth
- `POST /api/auth/register/` — register, returns `access` and `refresh`
- `POST /api/auth/login/` — login, returns tokens
- `POST /api/auth/logout/` — logout (client discards tokens)
- `GET /api/auth/me/` — validate token and return profile
- `PUT /api/auth/profile/` — update profile fields

Sessions & messages
- `GET /api/db/sessions/` — list user sessions
- `POST /api/db/sessions/` — create a session
- `GET /api/db/sessions/<id>/messages/` — list messages for a session (user-scoped)

Streaming & chat
- `POST /api/chat/stream/start/` — create a `StreamRequest` (returns `id`)
- `GET /api/chat/stream/?id=<id>` — SSE stream that emits `start`, `token`, `end` events
- `POST /api/council/stream/start/` and `GET /api/council/stream/?id=<id>` — multi-model council runs

Image generation & vision
- `POST /api/image/generate/start/` — start image generation (returns id)
- `GET /api/image/generate/stream/?id=<id>` — SSE progress/events for images
- Vision endpoints accept image data URLs and return metadata/summary
- `POST /api/vision/analyze/start/` — start vision analysis job from uploaded video or webcam
- `GET /api/vision/analyze/status/` — check status of vision analysis job
- `GET /api/vision/analyze/stream/` — SSE stream for vision analysis progress events

Video generation
- `POST /api/video/start/` — start video generation from text prompt
- `GET /api/video/stream/?id=<id>` — SSE stream for video generation progress
- `GET /api/video/status/?id=<id>` — check video generation status

RAG
- `POST /api/rag/index/` — index a directory for retrieval-augmented responses (server enforces allowlist)

For full request/response examples, see `backend/app/views.py` and the frontend service wrappers in `frontend/src/services/`.

--

## Streaming (SSE) details

Typical flow:

1. Client `POST /.../stream/start/` with prompt and options → server creates `StreamRequest` record and returns `id`.
2. Client opens an `EventSource` to `/.../stream/?id=<id>`.
3. Server streams events: `start` (model/run meta), repeated `token` events for chunks, and `end` with final status/metrics.

Important: `EventSource` cannot set custom headers (e.g., Authorization). The project uses the `stream/start` pattern (an authenticated POST that returns an id) so the SSE connection can be authorized server-side by id. Alternatively, use secure cookies in production.

--

## Auth & security notes

- Development: frontend persists tokens in `localStorage` under key `pakna-auth` and calls `GET /api/auth/me/` on init (see `frontend/src/store/councilStore.ts`).
- Production recommendations: prefer httpOnly cookies for tokens or short-lived access tokens with refresh rotation and server-side revocation/blacklisting.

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
