# Ollama models used by Pakna Council

This project uses local Ollama models. The *model weights* are not stored in this repo.

## Where the real model files live
Ollama stores downloaded model blobs in your local Ollama data directory (outside the repo), commonly:
- macOS (default): `~/.ollama/models`

So when you "download the models", they will appear there.

## What this folder contains
This folder contains **Modelfiles** (model definition files) for each of the 5 models referenced by the frontend.
They act as reproducible references for which model tags the app expects.

## Download all 5 models
Run:

```bash
./scripts/pull_ollama_models.sh
```

That will run `ollama pull` for each model tag.
