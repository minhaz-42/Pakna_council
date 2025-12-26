# Pakna Council

Pakna Council is a web-based multi-model “AI Council” that runs local models via Ollama.

- Multi-model answers in parallel
- Real-time streaming (token-by-token) like ChatGPT (SSE)
- Optional vision: image upload + live camera motion detection (requires a vision model)
- Optional image generation: Stable Diffusion via a local Automatic1111 server (SSE progress)
- Optional RAG directory indexing (lists files; embeddings/retrieval not implemented yet)

## Tech stack

- Backend: Django (serves the SPA + JSON/SSE APIs)
- Frontend: Vite + React + TypeScript + Zustand
- Local inference: Ollama (HTTP API)
- Optional image backend: Automatic1111 Stable Diffusion Web UI (HTTP API)

## Project layout

- `manage.py` (repo root): convenience wrapper (runs Django from `backend/`)
- `backend/`: Django project (`pakna_council_backend`) + app (`app`)
- `frontend/`: Vite React app; production build output goes to `frontend/dist`
- `models/ollama/`: Modelfiles (model definitions), not the model weights
- `scripts/`: helper scripts (e.g. pull the default Ollama models)

## Prerequisites

- Python 3.11+
- Node.js 18+
- Ollama installed and running

Optional:

- Automatic1111 (Stable Diffusion Web UI) running with `--api` for image generation

On macOS:

```bash
brew install ollama
brew services start ollama
```

## Install

### 1) Backend (Django)

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt

python manage.py migrate
python manage.py runserver
```

Open: `http://127.0.0.1:8000/`

### 2) Frontend (build for Django)

The Django backend serves the built SPA from `frontend/dist`.

```bash
npm --prefix frontend install
npm --prefix frontend run build
```

Then refresh `http://127.0.0.1:8000/`.

### Optional: frontend dev server

If you prefer Vite dev server with proxy to Django:

```bash
npm --prefix frontend run dev
```

Open: `http://127.0.0.1:5173/`

## Ollama models

The frontend’s default council models are defined in `frontend/src/mockData.ts` and are expected to exist in your local Ollama install.

Quickest way to pull the default set:

```bash
./scripts/pull_ollama_models.sh
```

### Text models (example set)

```bash
ollama pull qwen2.5:1.5b
ollama pull gemma2:2b
ollama pull llama3.2:1b
ollama pull smollm2:1.7b
ollama pull tinyllama:1.1b
```

### Vision model (required for image understanding + live camera)

The live camera motion pipeline in the UI currently uses `llava:7b`.

```bash
ollama pull llava:7b
```

Verify installed models:

```bash
ollama list
```

## Features

### Streaming (like ChatGPT)

The UI streams tokens live via Server-Sent Events (SSE).

Backend streaming endpoints:

- `POST /api/chat/stream/start/` → returns stream id
- `GET  /api/chat/stream/?id=...` → SSE events: `start`, `token`, `end`
- `POST /api/council/stream/start/` → returns stream id
- `GET  /api/council/stream/?id=...` → SSE for parallel model answers + final

### RAG directory indexing (UI support)

- `POST /api/rag/index/` indexes a directory and returns a file list.
- This is currently **index-only** (audit/UI support). It does not do embeddings or retrieval yet.

### Image generation (optional)

The UI can request image generation (with SSE progress) from a local Stable Diffusion backend.

Backend endpoints:

- `POST /api/image/generate/start/` → returns stream id
- `GET  /api/image/generate/stream/?id=...` → SSE events: `start`, `progress`, `image`, `image_error`, `end`

By default the backend targets Automatic1111 at `http://127.0.0.1:7860`.

### Vision

- Image upload in the chat bar (sends `data:image/...;base64,...`)
- Live camera mode (motion-detected): camera stays on, and when movement is detected it captures snapshots and streams a vision summary

Note: when an image is present, only vision-capable models receive the image payload; non-vision models still answer text-only.

## Django admin

```bash
python manage.py createsuperuser
```

Open: `http://127.0.0.1:8000/admin/`

## Troubleshooting

- Port 8000 busy: find and stop the process
	- `lsof -nP -iTCP:8000 -sTCP:LISTEN`
- Ollama unreachable
	- `brew services start ollama`
	- `curl http://127.0.0.1:11434/api/tags`
- Image generation errors
  - Start Automatic1111 with API enabled: `webui --api`
  - Ensure it’s reachable at `http://127.0.0.1:7860`
- Streaming not “typing”
	- If serving via Django at `:8000`, run `npm --prefix frontend run build` and hard refresh (Cmd+Shift+R)

## RAG directory allowlist

Make sure the directory you enter is allowed by the backend (by default it only allows paths under the repo root; see the allowlist logic in `backend/app/views.py`). If you want to index `/path/to/docs` outside the repo, you’ll need to add it to `RAG_ALLOWED_ROOTS` in Django settings.

## Configuration

Environment variables (optional):

- `PAKNA_IMAGE_GEN_BACKEND`: `a1111` (default) or `disabled`
- `PAKNA_A1111_BASE_URL`: Automatic1111 base URL (default `http://127.0.0.1:7860`)
- `PAKNA_IMAGE_MODEL_MAP`: JSON mapping from UI model tags to A1111 checkpoint names
	- Example: `export PAKNA_IMAGE_MODEL_MAP='{"stable-diffusion:xl":"sd_xl_base_1.0.safetensors"}'`

