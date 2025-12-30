import json
import time
import os
from typing import Dict, Any
import requests
from django.utils import timezone
from django.conf import settings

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
    msg = {"event": event, "payload": payload, "timestamp": timezone.now().isoformat()}

    # Best-effort: persist progress into DB so the SSE fallback (DB polling) can show updates
    # even when Redis isn't available.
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
        duration = plan.get("duration", 8)
        duration = max(5, min(15, int(duration)))
        fps = plan.get("fps", 16)
        fps = max(12, min(24, int(fps)))
        resolution = plan.get("resolution", "720p")
        if resolution not in ("480p", "720p"):
            resolution = "720p"

        plan["duration"] = duration
        plan["fps"] = fps
        plan["resolution"] = resolution

        job.plan = plan
        job.params = {"fps": fps, "resolution": resolution, "duration": duration}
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
                publish_event(job_id, "error", {"message": "Pillow is not installed; falling back to simulator", "recoverable": False})
                backend = "runpod"

        if backend == "frames":
            try:
                import subprocess
                from pathlib import Path

                media_root = Path(getattr(settings, "MEDIA_ROOT", "."))
                out_dir = media_root / "videos" / str(job.id)
                out_dir.mkdir(parents=True, exist_ok=True)

                # resolution mapping
                res = params.get("resolution", "720p")
                size = (1280, 720) if res == "720p" else (640, 480)
                fps = int(params.get("fps", 16))
                duration = int(params.get("duration", 8))
                frames = max(1, min(300, fps * duration))

                # simple font selection
                try:
                    font = ImageFont.load_default()
                except Exception:
                    font = None

                for i in range(frames):
                    pct = int((i / max(1, frames - 1)) * 100)
                    img = Image.new("RGB", size, color=(30, 30 + (i * 3) % 200, 60 + (i * 5) % 180))
                    draw = ImageDraw.Draw(img)
                    text = f"{final_prompt[:120]}\nFrame {i+1}/{frames} ({pct}%)"
                    # Draw centered text
                    try:
                        tw, th = draw.textsize(text, font=font)
                        draw.multiline_text(((size[0]-tw)/2, (size[1]-th)/2), text, fill=(255,255,255), font=font, align="center")
                    except Exception:
                        draw.text((20, 20), text, fill=(255,255,255))

                    frame_path = out_dir / f"frame_{i:04d}.png"
                    img.save(frame_path)

                    publish_event(job_id, "progress", {"percent": pct, "message": f"rendering frames ({i+1}/{frames})"})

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
                    publish_event(job_id, "error", {"message": f"ffmpeg failed: {exc}", "recoverable": False})
                    # fallback to simulator result
                    backend = "runpod"

                if backend == "frames":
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
                # fall through to other backends

        # default: RunPod adapter / simulator
        if RunPodAdapter is None:
            raise RuntimeError(
                "VIDEO_BACKEND is set to 'runpod' but RunPod adapter is unavailable. "
                "Either set backend='frames' (local), or configure RUNPOD_API_URL, or install missing dependencies."
            )

        adapter = RunPodAdapter(api_key=os.environ.get("RUNPOD_API_KEY"))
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
