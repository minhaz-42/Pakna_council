import json
import time
import os
from typing import Dict, Any
import requests
from django.utils import timezone
from django.conf import settings


_EVENT_LOG_KEY = "_event_log"
_EVENT_SEQ_KEY = "_event_seq"
_EVENT_LOG_MAX_EVENTS = 200
_EVENT_LOG_MAX_EVENT_CHARS = 50_000


def _safe_jsonable(value: Any) -> Any:
    """Best-effort conversion to JSON-serializable structure.

    Avoids storing extremely large payloads in VideoJob.params.
    """
    try:
        json.dumps(value, default=str)
        return value
    except Exception:
        return str(value)


def _maybe_trim_event_payload(event: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    safe = _safe_jsonable(payload)
    if not isinstance(safe, dict):
        safe = {"raw": safe}
    try:
        s = json.dumps(safe, default=str)
        if len(s) <= _EVENT_LOG_MAX_EVENT_CHARS:
            return safe
        # Keep a small subset when too large.
        trimmed: Dict[str, Any] = {}
        for k in ("percent", "message", "status", "result_url", "error"):
            if k in safe:
                trimmed[k] = safe.get(k)
        trimmed["_note"] = f"payload trimmed for event '{event}'"
        return trimmed
    except Exception:
        return {"_note": f"payload unavailable for event '{event}'"}


def _should_log_event(event: str, payload: Dict[str, Any]) -> bool:
    """Decide whether to keep event in DB-backed replay log.

    We store all non-progress lifecycle events, and only selected progress events
    to keep the log small and useful.
    """
    if event in {"planning", "plan", "prompt", "start", "complete", "error"}:
        return True
    if event != "progress":
        return False
    percent = payload.get("percent") if isinstance(payload, dict) else None
    try:
        p = int(float(percent))
    except Exception:
        return False
    if p in {0, 1, 2, 3, 4, 99, 100}:
        return True
    return (p % 5) == 0


def _clamp_int(value, lo: int, hi: int, default: int) -> int:
    try:
        return max(lo, min(hi, int(float(value))))
    except Exception:
        return default


def _is_truthy(value: str | None) -> bool:
    return (value or "").strip().lower() in {"1", "true", "yes", "on"}


def _call_a1111_txt2img(prompt: str, width: int, height: int, steps: int = 20, cfg_scale: float = 6.5, timeout: float = 90.0) -> bytes:
    """Return PNG bytes from Automatic1111 txt2img API."""
    import base64

    base = os.environ.get("A1111_URL", "http://127.0.0.1:7860").rstrip("/")
    url = f"{base}/sdapi/v1/txt2img"
    payload = {
        "prompt": prompt,
        "negative_prompt": os.environ.get("A1111_NEGATIVE", ""),
        "steps": int(steps),
        "cfg_scale": float(cfg_scale),
        "width": int(width),
        "height": int(height),
        "sampler_name": os.environ.get("A1111_SAMPLER", "DPM++ 2M Karras"),
    }
    resp = requests.post(url, json=payload, timeout=timeout)
    resp.raise_for_status()
    data = resp.json()
    images = data.get("images") or []
    if not images:
        raise RuntimeError("A1111 returned no images")
    b64 = images[0]
    if "," in b64:
        b64 = b64.split(",", 1)[1]
    return base64.b64decode(b64)

try:
    from redis import Redis
    REDIS_AVAILABLE = True
except ImportError:
    REDIS_AVAILABLE = False
    Redis = None

try:
    from celery import shared_task
    CELERY_AVAILABLE = True
except ImportError:
    CELERY_AVAILABLE = False
    # Provide a no-op decorator
    def shared_task(*args, **kwargs):
        def decorator(func):
            return func
        return decorator

try:
    from .adapters.runpod import RunPodAdapter
except ImportError:
    RunPodAdapter = None

# Redis client for pub/sub; can be overridden in tests by monkeypatching `publish_event`.
_REDIS_URL = getattr(settings, "REDIS_URL", os.environ.get("REDIS_URL", "redis://localhost:6379/0"))
try:
    from .models import VideoJob
    redis_client = Redis.from_url(_REDIS_URL) if REDIS_AVAILABLE else None
except Exception:
    redis_client = None


def publish_event(job_id: str, event: str, payload: Dict[str, Any], event_id: str | None = None):
    channel = f"video:job:{job_id}"
    msg: Dict[str, Any] = {"event": event, "payload": payload, "timestamp": timezone.now().isoformat()}

    # Best-effort: persist progress + a bounded event log into DB so SSE can replay
    # meaningful progress even when clients connect late or Redis isn't available.
    try:
        job = VideoJob.objects.filter(id=job_id).first()
        if job is not None:
            params = job.params if isinstance(job.params, dict) else {}
            if isinstance(payload, dict):
                if "percent" in payload and payload.get("percent") is not None:
                    params["progress_percent"] = payload.get("percent")
                if "message" in payload and payload.get("message"):
                    params["progress_message"] = payload.get("message")
                if "status" in payload and payload.get("status"):
                    params["progress_status"] = payload.get("status")

            # Append to replay log (bounded) with a monotonic seq number.
            seq = int(params.get(_EVENT_SEQ_KEY) or 0) + 1
            params[_EVENT_SEQ_KEY] = seq
            msg["seq"] = seq
            if _should_log_event(event, payload if isinstance(payload, dict) else {}):
                log = params.get(_EVENT_LOG_KEY)
                if not isinstance(log, list):
                    log = []
                log.append(
                    {
                        "seq": seq,
                        "event": event,
                        "payload": _maybe_trim_event_payload(event, payload if isinstance(payload, dict) else {"raw": payload}),
                        "timestamp": msg["timestamp"],
                    }
                )
                if len(log) > _EVENT_LOG_MAX_EVENTS:
                    log = log[-_EVENT_LOG_MAX_EVENTS :]
                params[_EVENT_LOG_KEY] = log
            job.params = params
            job.save(update_fields=["params", "updated_at"])
    except Exception:
        pass

    try:
        redis_client.publish(channel, json.dumps(msg, default=str))
    except Exception:
        # best-effort: swallow redis errors to keep pipeline running in constrained environments
        pass


def call_ollama(model: str, prompt: str, timeout: float = 2.0) -> str:
    """Call a local Ollama server to run a lightweight model and return text output.

    Expects Ollama HTTP API at OLLAMA_URL (env) or default http://localhost:11434/api/generate
    """
    ollama_url = os.environ.get("OLLAMA_URL", "http://localhost:11434/api/generate")
    payload = {"model": model, "prompt": prompt, "max_tokens": 512}
    try:
        resp = requests.post(ollama_url, json=payload, timeout=timeout)
        resp.raise_for_status()
        return resp.text
    except Exception as exc:
        raise RuntimeError(f"Ollama call failed: {exc}")


def parse_json_from_text(text: str):
    """Attempt to parse JSON from text response; return dict on success."""
    try:
        return json.loads(text)
    except Exception:
        # try to find first { ... }
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1:
            try:
                return json.loads(text[start:end+1])
            except Exception:
                pass
    raise ValueError("No JSON found in text")


@shared_task(bind=True)
def video_pipeline(self, job_id: str):
    job = VideoJob.objects.filter(id=job_id).first()
    if job is None:
        return

    try:
        job.status = "planning"
        job.save(update_fields=["status"])
        publish_event(job_id, "planning", {"message": "running local planning LLM"})

        # 1) Run creative director (gemma2:2b) to produce VideoPlan JSON
        gemma_prompt = (
            "You are a creative director. Produce a concise JSON object named VideoPlan with the following fields:"
            " title (string), duration (number, 5-15), fps (12-24), resolution ('480p'|'720p'), mood (string), scenes (array)."
            " Each scene must have id,start,end,description,camera_motion,lighting,transition_to_next."
            " Output ONLY the JSON object.\n\nUser prompt:\n" + job.prompt
        )
        try:
            gemma_out = call_ollama("gemma2:2b", gemma_prompt, timeout=2.0)
            plan = parse_json_from_text(gemma_out)
        except Exception:
            # Fallback simple plan if planning fails or times out
            plan = {
                "title": "Auto plan",
                "duration": min(max(5, 8), 15),
                "fps": 16,
                "resolution": "720p",
                "mood": "neutral",
                "scenes": [
                    {"id": "s1", "start": 0, "end": 8, "description": job.prompt[:200], "camera_motion": "slow-pan", "lighting": "soft", "transition_to_next": "cut"}
                ],
            }

        # enforce duration and fps/resolution rules
        existing_params = job.params if isinstance(job.params, dict) else {}

        requested_duration = existing_params.get("duration")
        requested_fps = existing_params.get("fps")
        requested_resolution = existing_params.get("resolution")

        duration = requested_duration if requested_duration is not None else plan.get("duration", 8)
        duration = max(5, min(15, int(float(duration))))

        fps = requested_fps if requested_fps is not None else plan.get("fps", 16)
        fps = max(12, min(24, int(float(fps))))

        resolution = requested_resolution if requested_resolution is not None else plan.get("resolution", "720p")
        if resolution not in ("480p", "720p"):
            resolution = "720p"

        plan["duration"] = duration
        plan["fps"] = fps
        plan["resolution"] = resolution

        job.plan = plan
        merged_params = dict(existing_params)
        merged_params.update({"fps": fps, "resolution": resolution, "duration": duration})
        job.params = merged_params
        job.status = "submitted"
        job.save()
        publish_event(job_id, "plan", {"plan": plan})

        # 2) Run prompt optimizer (qwen2.5:1.5b)
        qwen_prompt = (
            "You are a technical prompt optimizer for video backends. Given the VideoPlan JSON, output a JSON object with keys: final_prompt (string) and params (object: fps,resolution,steps)."
            " Output only JSON.\n\nVideoPlan:\n" + json.dumps(plan)
        )
        try:
            qwen_out = call_ollama("qwen2.5:1.5b", qwen_prompt, timeout=2.0)
            optimized = parse_json_from_text(qwen_out)
            final_prompt = optimized.get("final_prompt") or optimized.get("prompt") or str(plan)
            params = optimized.get("params", job.params)
        except Exception:
            final_prompt = f"Video: {plan.get('title')} - {plan['scenes'][0]['description']}"
            params = job.params

        publish_event(job_id, "prompt", {"final_prompt": final_prompt, "params": params})
        # 3) Submit to backend adapter — support a lightweight "frames" backend
        job.status = "running"
        job.save(update_fields=["status"])
        publish_event(job_id, "start", {"message": "submitted to backend"})

        backend = job.backend or os.environ.get("VIDEO_BACKEND", "runpod")

        if backend == "frames":
            # Generate frames using Pillow and stitch with ffmpeg into an MP4
            try:
                from PIL import Image, ImageDraw, ImageFont
            except Exception:
                raise RuntimeError("Pillow is not installed (required for backend='frames').")

        if backend == "frames":
            try:
                import subprocess
                from pathlib import Path
                import random

                media_root = Path(getattr(settings, "MEDIA_ROOT", "."))
                out_dir = media_root / "videos" / str(job.id)
                out_dir.mkdir(parents=True, exist_ok=True)

                # resolution mapping
                res = (params.get("resolution") or "720p")
                size = (1280, 720) if res == "720p" else (640, 480)
                fps = _clamp_int(params.get("fps", 16), 12, 24, 16)
                duration = _clamp_int(params.get("duration", 8), 5, 15, 8)
                total_frames = max(1, min(600, fps * duration))

                require_a1111 = _is_truthy(os.environ.get("VIDEO_FRAMES_REQUIRE_A1111"))
                enable_a1111 = not _is_truthy(os.environ.get("VIDEO_FRAMES_DISABLE_A1111"))

                scenes = []
                if isinstance(plan, dict):
                    raw_scenes = plan.get("scenes")
                    if isinstance(raw_scenes, list):
                        scenes = [s for s in raw_scenes if isinstance(s, dict)]
                if not scenes:
                    scenes = [{"id": "s1", "start": 0, "end": duration, "description": job.prompt[:200]}]

                # Compute per-scene frame budgets
                # If plan scenes are in seconds, use them; else distribute evenly.
                scene_frame_counts: list[int] = []
                scene_seconds: list[float] = []
                for s in scenes:
                    try:
                        st = float(s.get("start", 0))
                        en = float(s.get("end", 0))
                        sec = max(0.1, en - st)
                    except Exception:
                        sec = 0.0
                    scene_seconds.append(sec)
                total_scene_sec = sum(scene_seconds)
                if total_scene_sec <= 0:
                    scene_frame_counts = [max(1, total_frames // len(scenes)) for _ in scenes]
                else:
                    for sec in scene_seconds:
                        scene_frame_counts.append(max(1, int(round((sec / total_scene_sec) * total_frames))))
                # Fix rounding drift
                drift = total_frames - sum(scene_frame_counts)
                if drift != 0 and scene_frame_counts:
                    scene_frame_counts[0] += drift

                publish_event(job_id, "progress", {"percent": 1, "message": "preparing scenes"})

                # Try to generate one key image per scene via A1111
                key_images = []
                a1111_error = None
                if enable_a1111:
                    try:
                        from io import BytesIO
                        for idx, s in enumerate(scenes):
                            desc = (s.get("description") or "").strip()
                            mood = (plan.get("mood") if isinstance(plan, dict) else "") or ""
                            scene_prompt = desc or final_prompt
                            full_prompt = f"{final_prompt}. Scene: {scene_prompt}. Mood: {mood}. Cinematic, high quality.".strip()

                            publish_event(job_id, "progress", {"percent": 2 + idx, "message": f"generating scene {idx+1}/{len(scenes)} image"})
                            png_bytes = _call_a1111_txt2img(full_prompt, width=size[0], height=size[1], steps=_clamp_int(params.get("steps", 20), 10, 40, 20))
                            key_images.append(Image.open(BytesIO(png_bytes)).convert("RGB"))
                    except Exception as exc:
                        a1111_error = str(exc)
                        key_images = []

                if not key_images:
                    if require_a1111:
                        raise RuntimeError(f"A1111 image generation failed: {a1111_error or 'unknown error'}")
                    publish_event(job_id, "progress", {"percent": 2, "message": "A1111 unavailable; using placeholder animation"})

                # Render frames
                frame_index = 0
                for s_idx, s in enumerate(scenes):
                    scene_frames = scene_frame_counts[s_idx] if s_idx < len(scene_frame_counts) else max(1, total_frames // max(1, len(scenes)))

                    # Choose base image
                    base_img = None
                    if key_images and s_idx < len(key_images):
                        base_img = key_images[s_idx]

                    # Randomize a gentle ken-burns motion
                    zoom_start = 1.00
                    zoom_end = random.choice([1.04, 1.06, 1.08])
                    pan_x = random.choice([-0.06, -0.03, 0.03, 0.06])
                    pan_y = random.choice([-0.04, -0.02, 0.02, 0.04])

                    for i in range(scene_frames):
                        t = 0.0 if scene_frames <= 1 else (i / (scene_frames - 1))
                        pct = int((frame_index / max(1, total_frames - 1)) * 100)

                        if base_img is None:
                            # placeholder background, but still prompt-aware text
                            img = Image.new("RGB", size, color=(30, 30 + (frame_index * 3) % 200, 60 + (frame_index * 5) % 180))
                        else:
                            # Ken Burns transform: resize then crop
                            z = zoom_start + (zoom_end - zoom_start) * t
                            target_w, target_h = size
                            src_w = int(round(target_w * z))
                            src_h = int(round(target_h * z))
                            tmp = base_img.resize((src_w, src_h), resample=Image.BICUBIC)

                            # pan center
                            cx = src_w / 2 + (pan_x * target_w) * (t - 0.5)
                            cy = src_h / 2 + (pan_y * target_h) * (t - 0.5)
                            left = int(round(cx - target_w / 2))
                            top = int(round(cy - target_h / 2))
                            left = max(0, min(left, src_w - target_w))
                            top = max(0, min(top, src_h - target_h))
                            img = tmp.crop((left, top, left + target_w, top + target_h))

                        frame_path = out_dir / f"frame_{frame_index:04d}.png"
                        img.save(frame_path)
                        frame_index += 1

                        if frame_index % max(1, fps // 2) == 0:
                            publish_event(job_id, "progress", {"percent": pct, "message": f"rendering ({pct}%)"})

                # Ensure we generated exactly total_frames
                if frame_index <= 0:
                    raise RuntimeError("No frames rendered")

                # stitch with ffmpeg
                out_mp4 = out_dir / "output.mp4"
                ff_cmd = [
                    "ffmpeg",
                    "-y",
                    "-framerate",
                    str(fps),
                    "-i",
                    str(out_dir / "frame_%04d.png"),
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    str(out_mp4),
                ]
                try:
                    subprocess.run(ff_cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except Exception as exc:
                    if isinstance(exc, FileNotFoundError):
                        raise RuntimeError("ffmpeg not found. Install it (macOS: brew install ffmpeg) and retry.")
                    else:
                        raise RuntimeError(f"ffmpeg failed: {exc}")

                # publish complete with a media URL path
                media_url = getattr(settings, "MEDIA_URL", "/media/")
                media_url = media_url if media_url.endswith("/") else (media_url + "/")
                result_url = f"{media_url}videos/{job.id}/output.mp4"
                job.result_url = result_url
                job.status = "complete"
                job.save(update_fields=["result_url", "status"])
                publish_event(job_id, "complete", {"result_url": result_url})
                return
            except Exception as exc:
                publish_event(job_id, "error", {"message": str(exc), "recoverable": False})
                raise

        # default: RunPod adapter / simulator
        if RunPodAdapter is None:
            raise RuntimeError(
                "backend='runpod' selected but RunPod adapter is unavailable. "
                "Use backend='frames' for local dev, or install/configure the RunPod adapter."
            )

        api_key = os.environ.get("RUNPOD_API_KEY")
        if not api_key:
            raise RuntimeError(
                "backend='runpod' selected but RUNPOD_API_KEY is not set. "
                "Use backend='frames' for local dev or set RUNPOD_API_KEY."
            )

        adapter = RunPodAdapter(api_key=api_key)
        handle = adapter.start_generation(str(job.id), final_prompt, params)

        # stream adapter events and forward to pubsub
        for ev in adapter.stream_events(handle):
            # ev must be normalized: {'percent':int,'message':str,'thumbnail_url':optional}
            publish_event(job_id, "progress", ev)

        result = adapter.get_result(handle)
        result_url = result.get("url")
        job.result_url = result_url
        job.status = "complete"
        job.save(update_fields=["result_url", "status"])
        publish_event(job_id, "complete", {"result_url": result_url})

    except Exception as exc:
        job.status = "failed"
        job.error = str(exc)
        job.save(update_fields=["status", "error"])
        publish_event(job_id, "error", {"message": str(exc), "recoverable": False})
        raise
