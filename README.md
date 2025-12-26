# Pakna Council

Pakna Council is a web-based multi-model "AI Council" that runs local models via Ollama. Get diverse perspectives from multiple AI models working together to solve problems.

## Features

- **Multi-Model Council**: Run multiple AI models in parallel and synthesize their answers
- **Real-time Streaming**: Token-by-token streaming responses like ChatGPT (SSE)
- **Dual Council Types**: 
  - **General Council**: For general questions and discussions
  - **Math Council**: Specialized for math and coding problems
- **Vision Support**: Image upload + live camera motion detection (requires vision model)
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
- qwen2.5:1.5b
- gemma2:2b
- llama3.2:1b
- smollm2:1.7b
- tinyllama:1.1b

#### For Math Council (Recommended):
```bash
ollama pull mathstral:7b
ollama pull qwen2.5-coder:7b
```

#### For Vision Features:
```bash
ollama pull llava:7b
```

## Usage

1. Open `http://127.0.0.1:8000/` in your browser
2. Select council type:
   - **General**: For general questions
   - **Math**: For math and programming problems
3. Type your question and press Enter
4. Watch as multiple models provide their perspectives
5. Get a synthesized final answer combining the best insights

## Configuration

### Math Council Models

Edit `backend/app/math_council_config.py` to customize math council models:

```python
DEFAULT_MATH_COUNCIL_MODELS = [
    MathCouncilModel(id="mathstral_7b", name="Mathstral 7B", tag="mathstral:7b"),
    MathCouncilModel(id="qwen_coder_7b", name="Qwen2.5 Coder 7B", tag="qwen2.5-coder:7b"),
    # Add more models...
]
```

### Environment Variables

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
4. Test thoroughly
5. Submit a pull request

## License

MIT License - See LICENSE file for details

## Acknowledgments

- Built with [Ollama](https://ollama.ai/) for local model inference
- Frontend powered by [Vite](https://vitejs.dev/) and [React](https://react.dev/)
- Backend powered by [Django](https://www.djangoproject.com/)
