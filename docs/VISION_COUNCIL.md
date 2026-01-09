# Vision Council API & Architecture

## Overview
The Vision Council system enables parallel analysis of images (including X-rays) using three configurable Vision-Language Models (VLMs), streaming each model’s reasoning via SSE, and synthesizing a final answer. It is designed for extensibility, local-first AI, and Mac hardware.

## Endpoints

### 1. Upload Image
`POST /api/vision-council/upload/`
- Accepts: multipart image (png, jpg, jpeg, dcm)
- Returns: `{ image_id, url, is_xray, is_dicom }`

### 2. Start Council Session
`POST /api/vision-council/stream/start/`
- Accepts: `{ image_id, prompt }`
- Returns: `{ session_id, status }`

### 3. Stream Council Output
`GET /api/vision-council/stream/?id=...`
- SSE stream
- Emits events:
  - `model_start`, `model_token`, `model_done`
  - `synthesis_start`, `synthesis_token`, `synthesis_done`

## Council Flow
- Each VLM receives the same image + prompt
- Inference runs in parallel
- Partial outputs streamed live
- Final synthesis after all models finish

## Models Supported
- LLaVA 7B (Ollama vision model)
- BLIP-2 (Hugging Face/local)
- Qwen2-VL (Hugging Face/local)
- Configurable via `PAKNA_VISION_COUNCIL_MODELS`

## Medical/X-ray Safety
- Non-diagnostic disclaimer
- `PAKNA_VISION_MEDICAL_MODE=1` enables medical mode

## Streaming
- Follows Pakna Council SSE auth pattern
- Uses Django `StreamingHttpResponse`

## Frontend
- `/vision-council` page
- Image upload, prompt input, live streaming panels, status indicators

## Configuration
- `PAKNA_VISION_COUNCIL_MODELS=llava:7b,blip2,qwen2-vl`
- `PAKNA_VISION_COUNCIL_FINAL_MODEL=qwen2.5:7b`
- `PAKNA_VISION_MEDICAL_MODE=1`
- `PAKNA_VISION_MAX_IMAGE_MB=20`

## Code Quality
- Follows Pakna Council patterns
- Extensible model runner abstraction
- Minimal pytest coverage

---
For further details, see code comments and council abstractions in `backend/app/vision_council/`.
