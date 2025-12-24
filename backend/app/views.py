from pathlib import Path
import json
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

from django.http import FileResponse, Http404, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.static import serve as static_serve

from .models import CouncilRun

FRONTEND_DIST_DIR = Path(__file__).resolve().parents[2] / "frontend" / "dist"
OLLAMA_BASE_URL = "http://127.0.0.1:11434"


def _ollama_generate(model: str, prompt: str, options: dict | None = None) -> dict:
    url = f"{OLLAMA_BASE_URL}/api/generate"
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
    }
    if options:
        payload["options"] = options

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


def _ollama_generate_safe(model: str, prompt: str, options: dict | None = None) -> dict:
    start = time.perf_counter()
    try:
        out = _ollama_generate(model=model, prompt=prompt, options=options)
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

    prompt = (body.get("prompt") or "").strip()
    history = body.get("history")
    models = body.get("models")
    if isinstance(models, str):
        models = [models]
    if models is None:
        models = []
    if not isinstance(models, list):
        return JsonResponse({"error": "models must be a list (or string)"}, status=400)

    models = [m.strip() for m in models if isinstance(m, str) and m.strip()]

    if not prompt:
        return JsonResponse({"error": "prompt is required"}, status=400)
    if not models:
        return JsonResponse({"error": "models is required"}, status=400)

    prompt_with_context = _build_contextual_prompt(prompt, history)

    # Run models in parallel (bounded) so one slow model doesn't block all others.
    max_workers = min(4, max(1, len(models)))
    results_by_model: dict[str, dict] = {}

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {pool.submit(_ollama_generate_safe, m, prompt_with_context): m for m in models}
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

    results = [results_by_model[m] for m in models]
    return JsonResponse({"prompt": prompt, "results": results})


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

    prompt = (body.get("prompt") or "").strip()
    history = body.get("history")
    models = body.get("models")
    if isinstance(models, str):
        models = [models]
    if models is None:
        models = []
    if not isinstance(models, list):
        return JsonResponse({"error": "models must be a list (or string)"}, status=400)

    models = [m.strip() for m in models if isinstance(m, str) and m.strip()]

    if not prompt:
        return JsonResponse({"error": "prompt is required"}, status=400)
    if not models:
        return JsonResponse({"error": "models is required"}, status=400)

    prompt_with_context = _build_contextual_prompt(prompt, history)

    # 1) Initial answers
    max_workers = min(4, max(1, len(models)))
    answers_by_model: dict[str, dict] = {}
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {
            pool.submit(_ollama_generate_safe, m, prompt_with_context, {"num_predict": 256}): m
            for m in models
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
