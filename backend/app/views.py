from pathlib import Path
import json
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from queue import Queue
from threading import Thread

from django.http import FileResponse, Http404, JsonResponse, StreamingHttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.static import serve as static_serve

from .models import CouncilRun, StreamRequest

FRONTEND_DIST_DIR = Path(__file__).resolve().parents[2] / "frontend" / "dist"
OLLAMA_BASE_URL = "http://127.0.0.1:11434"


def _ollama_generate(
    model: str,
    prompt: str,
    options: dict | None = None,
    images_b64: list[str] | None = None,
) -> dict:
    url = f"{OLLAMA_BASE_URL}/api/generate"
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
    }
    if options:
        payload["options"] = options
    if images_b64:
        payload["images"] = images_b64

    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    with urllib.request.urlopen(req, timeout=600) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw)


def _ollama_stream(
    model: str,
    prompt: str,
    options: dict | None = None,
    images_b64: list[str] | None = None,
):
    """Stream JSON-lines responses from Ollama /api/generate with stream=true."""

    url = f"{OLLAMA_BASE_URL}/api/generate"
    payload: dict = {
        "model": model,
        "prompt": prompt,
        "stream": True,
    }
    if options:
        payload["options"] = options
    if images_b64:
        payload["images"] = images_b64

    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    with urllib.request.urlopen(req, timeout=600) as resp:
        for raw_line in resp:
            line = raw_line.decode("utf-8", errors="replace").strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except Exception:
                continue
            if isinstance(obj, dict):
                yield obj


def _parse_image_data_url(data_url: object) -> str | None:
    """Return base64 content from data:image/*;base64,..."""
    if not isinstance(data_url, str):
        return None
    s = data_url.strip()
    if not s.startswith("data:image/"):
        return None
    marker = ";base64,"
    idx = s.find(marker)
    if idx == -1:
        return None
    b64 = s[idx + len(marker) :].strip()
    return b64 or None


def _is_vision_model(model_tag: str) -> bool:
    tag = (model_tag or "").lower()
    # Heuristic: treat these families as vision-capable when running on Ollama.
    # Avoid matching generic "phi" unless it's explicitly a vision tag.
    if "llava" in tag:
        return True
    if "qwen2-vl" in tag or "qwen-vl" in tag:
        return True
    if "minicpm" in tag and "v" in tag:
        return True
    if "vision" in tag:
        return True
    return False


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _extract_text_and_image_from_body(body: dict) -> tuple[str, str | None]:
    """Accept either {prompt, image} or OpenAI-style {content:[{type,text},{type:image_url}]}"""

    prompt = (body.get("prompt") or "").strip()
    image_data_url = body.get("image")

    content = body.get("content")
    if isinstance(content, list) and content:
        text_parts: list[str] = []
        found_image: str | None = None
        for item in content:
            if not isinstance(item, dict):
                continue
            if item.get("type") == "text" and isinstance(item.get("text"), str):
                text_parts.append(item.get("text") or "")
            if item.get("type") == "image_url":
                image_url = item.get("image_url")
                if isinstance(image_url, dict) and isinstance(image_url.get("url"), str):
                    found_image = image_url.get("url")
        merged = "\n".join([t.strip() for t in text_parts if t.strip()]).strip()
        if merged:
            prompt = merged
        if found_image:
            image_data_url = found_image

    return prompt, image_data_url if isinstance(image_data_url, str) else None


def _ollama_generate_safe(
    model: str,
    prompt: str,
    options: dict | None = None,
    images_b64: list[str] | None = None,
) -> dict:
    start = time.perf_counter()
    try:
        out = _ollama_generate(model=model, prompt=prompt, options=options, images_b64=images_b64)
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        return {
            "model": model,
            "ok": True,
            "text": (out.get("response") or ""),
            "metrics": {
                "elapsedMs": elapsed_ms,
                "evalCount": out.get("eval_count"),
                "evalDurationNs": out.get("eval_duration"),
                "promptEvalCount": out.get("prompt_eval_count"),
                "promptEvalDurationNs": out.get("prompt_eval_duration"),
                "totalDurationNs": out.get("total_duration"),
            },
        }
    except urllib.error.HTTPError as exc:
        # Ollama is reachable but returned an error.
        try:
            body = exc.read().decode("utf-8", errors="replace")
        except Exception:
            body = ""
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        return {
            "model": model,
            "ok": False,
            "error": f"Ollama HTTP {exc.code}",
            "details": body.strip()[:2000],
            "metrics": {"elapsedMs": elapsed_ms},
        }
    except urllib.error.URLError as exc:
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        return {
            "model": model,
            "ok": False,
            "error": "Ollama unreachable",
            "hint": "Start it with: brew services start ollama",
            "details": str(exc),
            "metrics": {"elapsedMs": elapsed_ms},
        }
    except Exception as exc:
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        return {
            "model": model,
            "ok": False,
            "error": "Ollama call failed",
            "details": str(exc),
            "metrics": {"elapsedMs": elapsed_ms},
        }


def _truncate(text: str, limit: int) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)] + "…"


def _extract_json_object(text: str) -> dict | None:
    """Best-effort extraction of a JSON object from LLM output."""
    if not text:
        return None
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    snippet = text[start : end + 1]
    try:
        obj = json.loads(snippet)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _format_history(history: object, max_items: int = 12, max_chars_total: int = 2500) -> str:
    """Format a lightweight conversation history into a prompt section.

    Expected history item shape (best-effort):
      {"role": "user"|"model", "text": "...", "model": "optional"}
    """
    if not isinstance(history, list):
        return ""

    items: list[dict] = [h for h in history if isinstance(h, dict)]
    items = items[-max_items:]

    lines: list[str] = []
    for h in items:
        role = (h.get("role") or "").strip()
        text = _truncate(h.get("text") or "", 600)
        model = (h.get("model") or "").strip()

        if not text:
            continue

        if role == "user":
            lines.append(f"User: {text}")
        elif role == "model":
            prefix = f"Council" if not model else f"{model}"
            lines.append(f"{prefix}: {text}")
        else:
            lines.append(f"Context: {text}")

    joined = "\n".join(lines).strip()
    if not joined:
        return ""
    if len(joined) > max_chars_total:
        joined = joined[-max_chars_total:]

    return "CONVERSATION_SO_FAR:\n" + joined + "\n"


def _build_contextual_prompt(user_prompt: str, history: object) -> str:
    history_block = _format_history(history)
    if history_block:
        return (
            "You are an assistant in an ongoing conversation. Use the conversation so far as context.\n"
            + history_block
            + "\nLATEST_USER_MESSAGE:\n"
            + user_prompt
            + "\n"
        )
    return user_prompt


def _build_critique_prompt(
    reviewer_model: str, user_prompt: str, answers: list[dict], history: object
) -> str:
    answer_blocks: list[str] = []
    for a in answers:
        model = a.get("model")
        txt = _truncate(a.get("text") or "", 1200)
        answer_blocks.append(f"### {model}\n{txt}")

    joined_answers = "\n\n".join(answer_blocks)
    history_block = _format_history(history)
    return (
        "You are a council member reviewing multiple model answers.\n"
        "Your job: critique the answers, choose the best one, and explain why.\n"
        "Use the conversation so far as additional context if relevant.\n"
        "Return ONLY valid JSON (no markdown).\n\n"
        "Required JSON schema:\n"
        "{\n"
        '  "reviewer": "<your model tag>",\n'
        '  "best_model": "<one of the provided model tags>",\n'
        '  "scores": {"<model tag>": <1-10>, ...},\n'
        '  "notes": {"<model tag>": "short critique", ...},\n'
        '  "improvements": "short list of improvements for the best answer"\n'
        "}\n\n"
        + f"reviewer={reviewer_model}\n"
        + (history_block + "\n" if history_block else "")
        + f"USER_PROMPT:\n{user_prompt}\n\n"
        + "CANDIDATE_ANSWERS:\n"
        + f"{joined_answers}\n"
    )


def _build_final_prompt(
    user_prompt: str,
    best_model: str,
    answers: list[dict],
    critiques: list[dict],
    history: object,
) -> str:
    best_answer = next((a for a in answers if a.get("model") == best_model), None)
    best_text = _truncate((best_answer or {}).get("text") or "", 2000)

    critique_summaries: list[str] = []
    for c in critiques:
        reviewer = c.get("reviewer")
        improvements = _truncate(c.get("improvements") or "", 400)
        critique_summaries.append(f"- {reviewer}: {improvements}")

    history_block = _format_history(history)
    return (
        "You are the final editor of the Pakna Council.\n"
        "Use the selected best answer and improvements to produce the single best final answer.\n"
        "Use the conversation so far as context and keep the answer consistent with it.\n"
        "Output ONLY the final answer text (no headings).\n\n"
        + (history_block + "\n" if history_block else "")
        + f"USER_PROMPT:\n{user_prompt}\n\n"
        + f"SELECTED_BEST_MODEL: {best_model}\n\n"
        + f"SELECTED_BEST_ANSWER:\n{best_text}\n\n"
        + "IMPROVEMENTS_FROM_COUNCIL:\n"
        + "\n".join(critique_summaries)
        + "\n"
    )


@csrf_exempt
def chat(request):
    """POST /api/chat/ -> calls local Ollama and returns per-model responses.

    Body:
      {"prompt": "...", "models": ["qwen2.5:1.5b", ...]}
    """
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    try:
        body = json.loads((request.body or b"{}").decode("utf-8"))
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    prompt, image_data_url = _extract_text_and_image_from_body(body)
    history = body.get("history")
    models = body.get("models")
    if isinstance(models, str):
        models = [models]
    if models is None:
        models = []
    if not isinstance(models, list):
        return JsonResponse({"error": "models must be a list (or string)"}, status=400)

    models = [m.strip() for m in models if isinstance(m, str) and m.strip()]

    if not prompt and not image_data_url:
        return JsonResponse({"error": "prompt is required (or include an image)"}, status=400)
    if not models:
        return JsonResponse({"error": "models is required"}, status=400)

    prompt_with_context = _build_contextual_prompt(prompt, history)

    images_b64: list[str] = []
    if image_data_url:
        b64 = _parse_image_data_url(image_data_url)
        if b64:
            images_b64 = [b64]

    # Run models in parallel (bounded) so one slow model doesn't block all others.
    max_workers = min(4, max(1, len(models)))
    results_by_model: dict[str, dict] = {}

    vision_guard: set[str] = set()
    if images_b64:
        for m in models:
            if not _is_vision_model(m):
                vision_guard.add(m)

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {
            pool.submit(
                _ollama_generate_safe,
                m,
                prompt_with_context,
                None,
                images_b64 if images_b64 and m not in vision_guard else None,
            ): m
            for m in models
            if m not in vision_guard
        }
        for fut in as_completed(futures):
            model = futures[fut]
            try:
                results_by_model[model] = fut.result()
            except Exception as exc:
                results_by_model[model] = {
                    "model": model,
                    "ok": False,
                    "error": "Internal error",
                    "details": str(exc),
                }

    for m in vision_guard:
        results_by_model[m] = {
            "model": m,
            "ok": False,
            "error": "Model is not vision-capable",
        }

    results = [results_by_model[m] for m in models]
    return JsonResponse({"prompt": prompt, "results": results})


@csrf_exempt
def chat_stream_start(request):
    """POST /api/chat/stream/start/ -> returns a stream id for SSE."""
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    try:
        body = json.loads((request.body or b"{}").decode("utf-8"))
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    prompt, image_data_url = _extract_text_and_image_from_body(body)
    history = body.get("history")
    model = body.get("model")
    models = body.get("models")
    if not model and isinstance(models, list) and models:
        model = models[0]
    model = (model or "").strip() if isinstance(model, str) else ""

    if not prompt and not image_data_url:
        return JsonResponse({"error": "prompt is required (or include an image)"}, status=400)
    if not model:
        return JsonResponse({"error": "model is required"}, status=400)

    if image_data_url and not _is_vision_model(model):
        return JsonResponse({"error": "Model is not vision-capable"}, status=400)

    stream = StreamRequest.objects.create(
        kind=StreamRequest.Kind.CHAT,
        payload={
            "prompt": prompt,
            "history": history,
            "model": model,
            "image": image_data_url,
        },
    )
    return JsonResponse({"id": str(stream.id)})


def chat_stream(request):
    """GET /api/chat/stream/?id=... -> SSE token stream for a single model."""
    stream_id = request.GET.get("id")
    if not stream_id:
        return JsonResponse({"error": "id is required"}, status=400)

    try:
        sr = StreamRequest.objects.get(id=stream_id, kind=StreamRequest.Kind.CHAT)
    except Exception:
        return JsonResponse({"error": "stream not found"}, status=404)

    payload = sr.payload if isinstance(sr.payload, dict) else {}
    model = (payload.get("model") or "").strip()
    prompt = (payload.get("prompt") or "").strip()
    history = payload.get("history")
    image_data_url = payload.get("image")

    prompt_with_context = _build_contextual_prompt(prompt, history)
    images_b64 = []
    if image_data_url:
        b64 = _parse_image_data_url(image_data_url)
        if b64:
            images_b64 = [b64]

    def gen():
        started_at_ms = time.perf_counter() * 1000.0
        yield _sse("start", {"model": model})

        full_text = ""
        first_token_at_ms: float | None = None
        last_done_obj: dict | None = None
        try:
            if images_b64 and not _is_vision_model(model):
                yield _sse(
                    "end",
                    {
                        "model": model,
                        "ok": False,
                        "error": "Model is not vision-capable",
                    },
                )
                return

            for obj in _ollama_stream(model=model, prompt=prompt_with_context, options=None, images_b64=images_b64):
                if obj.get("done") is True:
                    last_done_obj = obj
                    break
                chunk = obj.get("response") or ""
                if not isinstance(chunk, str) or not chunk:
                    continue
                if first_token_at_ms is None:
                    first_token_at_ms = time.perf_counter() * 1000.0
                full_text += chunk
                yield _sse("token", {"model": model, "token": chunk})

            metrics = {
                "startedAtMs": started_at_ms,
                "firstTokenAtMs": first_token_at_ms,
                "completedAtMs": time.perf_counter() * 1000.0,
                "evalCount": (last_done_obj or {}).get("eval_count"),
                "totalDurationNs": (last_done_obj or {}).get("total_duration"),
                "promptEvalDurationNs": (last_done_obj or {}).get("prompt_eval_duration"),
            }
            yield _sse("end", {"model": model, "ok": True, "metrics": metrics})
        except urllib.error.HTTPError as exc:
            try:
                body = exc.read().decode("utf-8", errors="replace")
            except Exception:
                body = ""
            yield _sse(
                "end",
                {
                    "model": model,
                    "ok": False,
                    "error": f"Ollama HTTP {exc.code}",
                    "details": body.strip()[:2000],
                },
            )
        except Exception as exc:
            yield _sse("end", {"model": model, "ok": False, "error": str(exc)})

    resp = StreamingHttpResponse(gen(), content_type="text/event-stream")
    resp["Cache-Control"] = "no-cache"
    resp["X-Accel-Buffering"] = "no"
    return resp


@csrf_exempt
def council_stream_start(request):
    """POST /api/council/stream/start/ -> returns a stream id for SSE."""
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    try:
        body = json.loads((request.body or b"{}").decode("utf-8"))
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    prompt, image_data_url = _extract_text_and_image_from_body(body)
    history = body.get("history")
    models = body.get("models")
    if isinstance(models, str):
        models = [models]
    if models is None:
        models = []
    if not isinstance(models, list):
        return JsonResponse({"error": "models must be a list (or string)"}, status=400)
    models = [m.strip() for m in models if isinstance(m, str) and m.strip()]

    if not prompt and not image_data_url:
        return JsonResponse({"error": "prompt is required (or include an image)"}, status=400)
    if not models:
        return JsonResponse({"error": "models is required"}, status=400)

    warning: str | None = None
    if image_data_url:
        vision_models = [m for m in models if _is_vision_model(m)]
        if not vision_models:
            # Don't hard-fail: still run a text-only council and ignore the image.
            warning = "No vision-capable models selected; the image will be ignored. Add a vision model (e.g. LLaVA/Qwen2-VL/MiniCPM-V) to use image understanding."

    council_run = CouncilRun.objects.create(
        prompt=prompt,
        model_tags=models,
        answers=[],
        critiques=[],
        final={},
    )

    stream = StreamRequest.objects.create(
        kind=StreamRequest.Kind.COUNCIL,
        payload={
            "prompt": prompt,
            "history": history,
            "models": models,
            "image": image_data_url,
            "councilRunId": str(council_run.id),
        },
    )

    out = {"id": str(stream.id), "councilRunId": str(council_run.id)}
    if warning:
        out["warning"] = warning
    return JsonResponse(out)


def council_stream(request):
    """GET /api/council/stream/?id=... -> SSE token stream across council models."""
    stream_id = request.GET.get("id")
    if not stream_id:
        return JsonResponse({"error": "id is required"}, status=400)

    try:
        sr = StreamRequest.objects.get(id=stream_id, kind=StreamRequest.Kind.COUNCIL)
    except Exception:
        return JsonResponse({"error": "stream not found"}, status=404)

    payload = sr.payload if isinstance(sr.payload, dict) else {}
    prompt = (payload.get("prompt") or "").strip()
    history = payload.get("history")
    models = payload.get("models")
    image_data_url = payload.get("image")
    council_run_id = payload.get("councilRunId")

    if not isinstance(models, list) or not models:
        return JsonResponse({"error": "invalid stream payload"}, status=400)

    prompt_with_context = _build_contextual_prompt(prompt, history)
    images_b64: list[str] = []
    if image_data_url:
        b64 = _parse_image_data_url(image_data_url)
        if b64:
            images_b64 = [b64]

    q: Queue[tuple[str, dict]] = Queue()
    answers_by_model: dict[str, dict] = {}

    def producer(model: str) -> None:
        started_at_ms = time.perf_counter() * 1000.0
        q.put(("start", {"model": model, "stage": "answer"}))
        full_text = ""
        first_token_at_ms: float | None = None
        last_done_obj: dict | None = None

        try:
            # If the request includes an image, only vision models receive it.
            # Non-vision models still participate via text-only generation.
            images_for_model = images_b64 if (images_b64 and _is_vision_model(model)) else None

            for obj in _ollama_stream(
                model=model,
                prompt=prompt_with_context,
                options={"num_predict": 256},
                images_b64=images_for_model,
            ):
                if obj.get("done") is True:
                    last_done_obj = obj
                    break
                chunk = obj.get("response") or ""
                if not isinstance(chunk, str) or not chunk:
                    continue
                if first_token_at_ms is None:
                    first_token_at_ms = time.perf_counter() * 1000.0
                full_text += chunk
                q.put(("token", {"model": model, "stage": "answer", "token": chunk}))

            completed_at_ms = time.perf_counter() * 1000.0
            answers_by_model[model] = {
                "model": model,
                "ok": True,
                "text": full_text,
                "metrics": {
                    "startedAtMs": started_at_ms,
                    "firstTokenAtMs": first_token_at_ms,
                    "completedAtMs": completed_at_ms,
                    "evalCount": (last_done_obj or {}).get("eval_count"),
                    "totalDurationNs": (last_done_obj or {}).get("total_duration"),
                    "promptEvalDurationNs": (last_done_obj or {}).get("prompt_eval_duration"),
                },
            }
            q.put(("end", {"model": model, "stage": "answer", "ok": True, "metrics": answers_by_model[model]["metrics"]}))
        except urllib.error.HTTPError as exc:
            try:
                body_txt = exc.read().decode("utf-8", errors="replace")
            except Exception:
                body_txt = ""
            answers_by_model[model] = {
                "model": model,
                "ok": False,
                "error": f"Ollama HTTP {exc.code}",
                "details": body_txt.strip()[:2000],
                "metrics": {"startedAtMs": started_at_ms, "completedAtMs": time.perf_counter() * 1000.0},
            }
            q.put(("end", {"model": model, "stage": "answer", "ok": False, "error": f"Ollama HTTP {exc.code}"}))
        except Exception as exc:
            answers_by_model[model] = {
                "model": model,
                "ok": False,
                "error": "Stream failed",
                "details": str(exc),
                "metrics": {"startedAtMs": started_at_ms, "completedAtMs": time.perf_counter() * 1000.0},
            }
            q.put(("end", {"model": model, "stage": "answer", "ok": False, "error": "Stream failed"}))

    def gen():
        threads = [Thread(target=producer, args=(m,), daemon=True) for m in models]
        for t in threads:
            t.start()

        ended = 0
        while ended < len(models):
            event, data = q.get()
            yield _sse(event, data)
            if event == "end" and data.get("stage") == "answer":
                ended += 1

        for t in threads:
            t.join(timeout=0.2)

        # Deliberation stages (non-stream critiques, stream final)
        answers = [answers_by_model.get(m, {"model": m, "ok": False, "error": "missing"}) for m in models]
        ok_answers = [a for a in answers if a.get("ok") is True]

        critiques: list[dict] = []
        final: dict = {}

        if len(ok_answers) < 1:
            final = {"ok": False, "error": "No model responses available"}
            yield _sse("start", {"model": "council_final", "stage": "final"})
            yield _sse("token", {"model": "council_final", "stage": "final", "token": "No model responses available."})
            yield _sse("end", {"model": "council_final", "stage": "final", "ok": False})
        elif len(ok_answers) < 2:
            best = ok_answers[0]
            final = {
                "ok": True,
                "model": best.get("model"),
                "text": best.get("text") or "",
                "reason": "Only one model response available",
            }
            yield _sse("start", {"model": "council_final", "stage": "final"})
            yield _sse("token", {"model": "council_final", "stage": "final", "token": final.get("text") or ""})
            yield _sse("end", {"model": "council_final", "stage": "final", "ok": True})
        else:
            # Critiques
            critiques_by_reviewer: dict[str, dict] = {}

            def _critique_task(reviewer: str) -> dict:
                critique_prompt = _build_critique_prompt(reviewer, prompt, ok_answers, history)
                out = _ollama_generate_safe(reviewer, critique_prompt, {"num_predict": 256})
                if out.get("ok") is not True:
                    return {
                        "reviewer": reviewer,
                        "ok": False,
                        "error": out.get("error"),
                        "details": out.get("details"),
                        "metrics": out.get("metrics"),
                    }

                parsed = _extract_json_object(out.get("text") or "")
                if not parsed:
                    return {
                        "reviewer": reviewer,
                        "ok": False,
                        "error": "Failed to parse critique JSON",
                        "details": _truncate(out.get("text") or "", 2000),
                        "metrics": out.get("metrics"),
                    }

                best_model = parsed.get("best_model")
                if not isinstance(best_model, str) or best_model.strip() not in {a.get("model") for a in ok_answers}:
                    return {
                        "reviewer": reviewer,
                        "ok": False,
                        "error": "Invalid best_model in critique",
                        "details": json.dumps(parsed)[:2000],
                        "metrics": out.get("metrics"),
                    }

                return {
                    "reviewer": reviewer,
                    "ok": True,
                    "best_model": best_model.strip(),
                    "scores": parsed.get("scores") if isinstance(parsed.get("scores"), dict) else {},
                    "notes": parsed.get("notes") if isinstance(parsed.get("notes"), dict) else {},
                    "improvements": parsed.get("improvements") if isinstance(parsed.get("improvements"), str) else "",
                    "metrics": out.get("metrics"),
                }

            with ThreadPoolExecutor(max_workers=min(4, len(ok_answers))) as pool:
                futures = {pool.submit(_critique_task, a.get("model")): a.get("model") for a in ok_answers}
                for fut in as_completed(futures):
                    reviewer = futures[fut]
                    try:
                        critiques_by_reviewer[reviewer] = fut.result()
                    except Exception as exc:
                        critiques_by_reviewer[reviewer] = {
                            "reviewer": reviewer,
                            "ok": False,
                            "error": "Internal error",
                            "details": str(exc),
                        }

            critiques = [critiques_by_reviewer[a.get("model")] for a in ok_answers]
            ok_critiques = [c for c in critiques if c.get("ok") is True]
            votes: dict[str, int] = {a.get("model"): 0 for a in ok_answers}
            for c in ok_critiques:
                bm = c.get("best_model")
                if isinstance(bm, str) and bm in votes:
                    votes[bm] += 1

            # Prefer a vision-capable winner when an image is present and at least one vision model answered.
            if images_b64:
                vision_ok = [a for a in ok_answers if _is_vision_model(a.get("model") or "")]
                if vision_ok:
                    vision_votes = {m.get("model"): votes.get(m.get("model"), 0) for m in vision_ok}
                    best_model = max(vision_votes.items(), key=lambda kv: kv[1])[0]
                else:
                    best_model = max(votes.items(), key=lambda kv: kv[1])[0]
            else:
                best_model = max(votes.items(), key=lambda kv: kv[1])[0]

            # Stream final synthesis
            final_prompt = _build_final_prompt(prompt, best_model, ok_answers, ok_critiques, history)
            yield _sse("start", {"model": "council_final", "stage": "final", "bestModel": best_model})

            full_final = ""
            last_done_obj: dict | None = None
            try:
                for obj in _ollama_stream(best_model, final_prompt, options={"num_predict": 384}):
                    if obj.get("done") is True:
                        last_done_obj = obj
                        break
                    chunk = obj.get("response") or ""
                    if not isinstance(chunk, str) or not chunk:
                        continue
                    full_final += chunk
                    yield _sse("token", {"model": "council_final", "stage": "final", "token": chunk})

                final = {
                    "ok": True,
                    "model": best_model,
                    "text": full_final,
                    "votes": votes,
                    "metrics": {
                        "evalCount": (last_done_obj or {}).get("eval_count"),
                        "totalDurationNs": (last_done_obj or {}).get("total_duration"),
                        "promptEvalDurationNs": (last_done_obj or {}).get("prompt_eval_duration"),
                    },
                }
                yield _sse("end", {"model": "council_final", "stage": "final", "ok": True})
            except Exception:
                # Fallback to best initial answer
                best_answer = next((a for a in ok_answers if a.get("model") == best_model), ok_answers[0])
                final = {
                    "ok": True,
                    "model": best_model,
                    "text": best_answer.get("text") or "",
                    "votes": votes,
                    "reason": "Final synthesis failed; returning selected best initial answer",
                }
                yield _sse("token", {"model": "council_final", "stage": "final", "token": final.get("text") or ""})
                yield _sse("end", {"model": "council_final", "stage": "final", "ok": True})

        # Persist best-effort
        if isinstance(council_run_id, str) and council_run_id:
            try:
                CouncilRun.objects.filter(id=council_run_id).update(
                    answers=answers,
                    critiques=critiques,
                    final=final,
                )
            except Exception:
                pass

    resp = StreamingHttpResponse(gen(), content_type="text/event-stream")
    resp["Cache-Control"] = "no-cache"
    resp["X-Accel-Buffering"] = "no"
    return resp


@csrf_exempt
def council(request):
    """POST /api/council/ -> multi-round deliberation.

    Steps:
      1) each model answers the prompt
      2) each model critiques others and votes for best answer
      3) council produces a final best answer

    Body:
      {"prompt": "...", "models": ["qwen2.5:1.5b", ...]}
    """
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    try:
        body = json.loads((request.body or b"{}").decode("utf-8"))
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    prompt, image_data_url = _extract_text_and_image_from_body(body)
    history = body.get("history")
    models = body.get("models")
    if isinstance(models, str):
        models = [models]
    if models is None:
        models = []
    if not isinstance(models, list):
        return JsonResponse({"error": "models must be a list (or string)"}, status=400)

    models = [m.strip() for m in models if isinstance(m, str) and m.strip()]

    if not prompt and not image_data_url:
        return JsonResponse({"error": "prompt is required (or include an image)"}, status=400)
    if not models:
        return JsonResponse({"error": "models is required"}, status=400)

    prompt_with_context = _build_contextual_prompt(prompt, history)

    images_b64: list[str] = []
    if image_data_url:
        b64 = _parse_image_data_url(image_data_url)
        if b64:
            images_b64 = [b64]

    # 1) Initial answers
    max_workers = min(4, max(1, len(models)))
    answers_by_model: dict[str, dict] = {}
    vision_guard: set[str] = set()
    if images_b64:
        for m in models:
            if not _is_vision_model(m):
                vision_guard.add(m)

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {
            pool.submit(
                _ollama_generate_safe,
                m,
                prompt_with_context,
                {"num_predict": 256},
                images_b64 if images_b64 and m not in vision_guard else None,
            ): m
            for m in models
            if m not in vision_guard
        }
        for fut in as_completed(futures):
            model = futures[fut]
            try:
                answers_by_model[model] = fut.result()
            except Exception as exc:
                answers_by_model[model] = {
                    "model": model,
                    "ok": False,
                    "error": "Internal error",
                    "details": str(exc),
                }

    for m in vision_guard:
        answers_by_model[m] = {
            "model": m,
            "ok": False,
            "error": "Model is not vision-capable",
        }

    answers = [answers_by_model[m] for m in models]
    ok_answers = [a for a in answers if a.get("ok") is True]

    # If fewer than 2 models responded, just return the best we have.
    if len(ok_answers) < 2:
        best = ok_answers[0] if ok_answers else None
        final = (
            {
                "ok": True,
                "model": best.get("model"),
                "text": best.get("text") or "",
                "reason": "Only one model response available",
            }
            if best
            else {
                "ok": False,
                "error": "No model responses available",
            }
        )
        return JsonResponse({"prompt": prompt, "answers": answers, "critiques": [], "final": final})

    # 2) Critiques + votes
    critiques_by_reviewer: dict[str, dict] = {}

    def _critique_task(reviewer: str) -> dict:
        critique_prompt = _build_critique_prompt(reviewer, prompt, ok_answers, history)
        out = _ollama_generate_safe(reviewer, critique_prompt, {"num_predict": 256})
        if out.get("ok") is not True:
            return {
                "reviewer": reviewer,
                "ok": False,
                "error": out.get("error"),
                "details": out.get("details"),
                "metrics": out.get("metrics"),
            }

        parsed = _extract_json_object(out.get("text") or "")
        if not parsed:
            return {
                "reviewer": reviewer,
                "ok": False,
                "error": "Failed to parse critique JSON",
                "details": _truncate(out.get("text") or "", 2000),
                "metrics": out.get("metrics"),
            }

        best_model = parsed.get("best_model")
        if not isinstance(best_model, str) or best_model.strip() not in {a.get("model") for a in ok_answers}:
            return {
                "reviewer": reviewer,
                "ok": False,
                "error": "Invalid best_model in critique",
                "details": json.dumps(parsed)[:2000],
                "metrics": out.get("metrics"),
            }

        return {
            "reviewer": reviewer,
            "ok": True,
            "best_model": best_model.strip(),
            "scores": parsed.get("scores") if isinstance(parsed.get("scores"), dict) else {},
            "notes": parsed.get("notes") if isinstance(parsed.get("notes"), dict) else {},
            "improvements": parsed.get("improvements") if isinstance(parsed.get("improvements"), str) else "",
            "metrics": out.get("metrics"),
        }

    with ThreadPoolExecutor(max_workers=min(4, len(ok_answers))) as pool:
        futures = {pool.submit(_critique_task, a.get("model")): a.get("model") for a in ok_answers}
        for fut in as_completed(futures):
            reviewer = futures[fut]
            try:
                critiques_by_reviewer[reviewer] = fut.result()
            except Exception as exc:
                critiques_by_reviewer[reviewer] = {
                    "reviewer": reviewer,
                    "ok": False,
                    "error": "Internal error",
                    "details": str(exc),
                }

    critiques = [critiques_by_reviewer[a.get("model")] for a in ok_answers]
    ok_critiques = [c for c in critiques if c.get("ok") is True]

    # Vote aggregation
    votes: dict[str, int] = {a.get("model"): 0 for a in ok_answers}
    for c in ok_critiques:
        bm = c.get("best_model")
        if isinstance(bm, str) and bm in votes:
            votes[bm] += 1

    # Determine winner
    best_model = max(votes.items(), key=lambda kv: kv[1])[0]

    # 3) Final answer: winner model synthesizes improvements
    final_prompt = _build_final_prompt(prompt, best_model, ok_answers, ok_critiques, history)
    final_out = _ollama_generate_safe(best_model, final_prompt, {"num_predict": 384})
    if final_out.get("ok") is True:
        final = {
            "ok": True,
            "model": best_model,
            "text": final_out.get("text") or "",
            "votes": votes,
            "metrics": final_out.get("metrics"),
        }
    else:
        # Fallback: return the selected best initial answer
        best_answer = next((a for a in ok_answers if a.get("model") == best_model), ok_answers[0])
        final = {
            "ok": True,
            "model": best_model,
            "text": best_answer.get("text") or "",
            "votes": votes,
            "reason": "Final synthesis failed; returning selected best initial answer",
        }

    payload = {"prompt": prompt, "answers": answers, "critiques": critiques, "final": final}
    try:
        CouncilRun.objects.create(
            prompt=prompt,
            model_tags=models,
            answers=answers,
            critiques=critiques,
            final=final,
        )
    except Exception:
        # Persistence is best-effort; API should still succeed.
        pass
    return JsonResponse(payload)


def health_check(request):
    return JsonResponse(
        {
            "service": "Pakna Council API",
            "status": "healthy",
            "next_actions": [
                "POST /proposals to seed a review",
                "GET /cycles to inspect ongoing deliberations",
            ],
        }
    )


def pillars(request):
    return JsonResponse(
        {
            "pillars": [
                "Transparency",
                "Multi-perspective debate",
                "Evidence-first resolution",
            ]
        }
    )


def spa_index(request):
    """Serve the built React app (frontend/dist/index.html) via Django."""
    index_file = FRONTEND_DIST_DIR / "index.html"
    if not index_file.exists():
        return JsonResponse(
            {
                "error": "Frontend not built",
                "hint": "Run: npm --prefix frontend run build",
                "expected": str(index_file),
            },
            status=500,
        )

    response = FileResponse(index_file.open("rb"), content_type="text/html")
    response["Cache-Control"] = "no-store"
    return response


def frontend_assets(request, path: str):
    """Serve Vite build assets from frontend/dist/assets at /assets/* (dev convenience)."""
    assets_dir = FRONTEND_DIST_DIR / "assets"
    if not assets_dir.exists():
        raise Http404("Assets directory not found; build the frontend first")
    response = static_serve(request, path, document_root=str(assets_dir))
    response["Cache-Control"] = "no-store"
    return response


def frontend_root_file(request, path: str):
    """Serve root-level built files like /vite.svg or /favicon.ico if present."""
    file_path = FRONTEND_DIST_DIR / path
    if not file_path.exists():
        raise Http404("File not found")
    response = static_serve(request, path, document_root=str(FRONTEND_DIST_DIR))
    response["Cache-Control"] = "no-store"
    return response
