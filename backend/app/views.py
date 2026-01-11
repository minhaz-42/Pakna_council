from pathlib import Path
import base64
import os
import json
import socket
import shutil
import subprocess
import time
import uuid
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from queue import Empty, Queue
from threading import Lock, Thread

from django.conf import settings
from django.http import FileResponse, Http404, JsonResponse, StreamingHttpResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.static import serve as static_serve

from .models import ChatMessage, ChatSession, CouncilRun, RagIndex, StreamRequest
from .math_council_config import (
    MATH_COUNCIL_SYSTEM_PROMPT,
    load_math_council_final_model_tag,
    load_math_council_models,
)
from .math_verifier import verify_answer, log_verification

# REST / auth helpers
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView
from .vision_handler import (
    VisionValidationError,
    VisionMetadata,
    build_vision_prompt,
    cleanup_temp_images,
    encode_image_to_base64,
    log_vision_operation,
    normalize_uploaded_image,
    save_temp_image,
    TEMP_IMAGES_DIR,
    validate_image,
)

FRONTEND_DIST_DIR = Path(__file__).resolve().parents[2] / "frontend" / "dist"
OLLAMA_BASE_URL = "http://127.0.0.1:11434"

# Logging (persistent rotating file for synthesis-related events)
import logging
from logging.handlers import RotatingFileHandler

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)
try:
    LOGS_DIR = Path(__file__).resolve().parents[2] / "logs"
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    fh = RotatingFileHandler(str(LOGS_DIR / "synthesis.log"), maxBytes=5_000_000, backupCount=3)
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logger.addHandler(fh)
except Exception:
    # Best-effort: don't fail startup if logging can't be configured
    logging.basicConfig()

import re
import sys


def _env_int(name: str, default: int, *, min_value: int = 1, max_value: int = 32768) -> int:
    raw = os.getenv(name)
    try:
        val = int(raw) if raw is not None and str(raw).strip() else int(default)
    except Exception:
        val = int(default)
    if val < min_value:
        return min_value
    if val > max_value:
        return max_value
    return val


# Token budgets (Ollama "num_predict")
#
# Defaults are intentionally generous to reduce truncation. Adjust via env vars:
# - PAKNA_NUM_PREDICT (global default)
# - PAKNA_NUM_PREDICT_ANSWER / _CRITIQUE / _FINAL / _COMPRESS
DEFAULT_NUM_PREDICT = _env_int("PAKNA_NUM_PREDICT", 4096)
NUM_PREDICT_ANSWER = _env_int("PAKNA_NUM_PREDICT_ANSWER", DEFAULT_NUM_PREDICT)
NUM_PREDICT_CRITIQUE = _env_int("PAKNA_NUM_PREDICT_CRITIQUE", DEFAULT_NUM_PREDICT)
NUM_PREDICT_FINAL = _env_int("PAKNA_NUM_PREDICT_FINAL", DEFAULT_NUM_PREDICT)

# This is used for SD prompt compression and should remain relatively small/fast.
NUM_PREDICT_COMPRESS = _env_int("PAKNA_NUM_PREDICT_COMPRESS", 256, max_value=2048)


def _dt_iso(dt) -> str:
    try:
        # Ensure an ISO string with timezone info; keep it simple.
        if hasattr(dt, "isoformat"):
            return dt.isoformat()
    except Exception:
        pass
    return timezone.now().isoformat()


def _parse_uuid_str(s: object) -> str | None:
    # Keep dependency surface tiny; validate via uuid.UUID.
    import uuid

    if not isinstance(s, str):
        return None
    raw = s.strip()
    if not raw:
        return None
    try:
        uuid.UUID(raw)
        return raw
    except Exception:
        return None


def uid(prefix: str) -> str:
    """Generate a unique ID with the given prefix.
    
    Args:
        prefix: String prefix (e.g., 'stream', 'vision')
        
    Returns:
        Prefixed unique ID (e.g., 'stream-a1b2c3d4')
    """
    import uuid
    short_id = str(uuid.uuid4()).split('-')[0]
    return f"{prefix}-{short_id}"


@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def db_sessions(request):
    """GET/POST /api/db/sessions/ - minimal DB-backed chat sessions API.

    - Authenticated users see only their own sessions.
    - Anonymous users see anonymous sessions (user is null).
    """
    user = getattr(request, "user", None)

    if request.method == "GET":
        items = []
        if user and getattr(user, "is_authenticated", False):
            qs = ChatSession.objects.filter(user=user)
        else:
            qs = ChatSession.objects.filter(user__isnull=True)

        for s in qs.order_by("-created_at")[:200]:
            items.append(
                {
                    "id": str(s.id),
                    "title": s.title,
                    "createdAtIso": _dt_iso(s.created_at),
                }
            )
        return JsonResponse({"sessions": items})

    # POST: create a new session (anonymous if not authenticated).
    if request.method == "POST":
        data = request.data if hasattr(request, "data") else json.loads(request.body or "{}")
        title = (data.get("title") or "").strip()
        owner = user if user and getattr(user, "is_authenticated", False) else None
        s = ChatSession.objects.create(user=owner, title=title)
        return Response({"id": str(s.id), "title": s.title, "createdAtIso": _dt_iso(s.created_at)}, status=status.HTTP_201_CREATED)


# -----------------------
# Authentication endpoints
# -----------------------
@api_view(["POST"])
@permission_classes([AllowAny])
def api_register(request):
    """POST /api/auth/register/ - creates a new user and returns JWT tokens.

    Expected JSON: {username, password, display_name?}
    """
    User = get_user_model()
    data = request.data or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    display_name = (data.get("display_name") or "").strip()

    if not username or len(username) < 3:
        return Response({"error": "username must be at least 3 characters"}, status=status.HTTP_400_BAD_REQUEST)
    if not password or len(password) < 6:
        return Response({"error": "password must be at least 6 characters"}, status=status.HTTP_400_BAD_REQUEST)

    if User.objects.filter(username__iexact=username).exists():
        return Response({"error": "username already exists"}, status=status.HTTP_400_BAD_REQUEST)

    try:
        # run Django password validators
        validate_password(password)
    except Exception as exc:  # pragma: no cover - validator details
        return Response({"error": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

    user = User.objects.create_user(username=username, password=password)
    if display_name:
        try:
            user.profile.display_name = display_name
            user.profile.save()
        except Exception:
            # ignore profile save failure - profile should be auto-created by signal
            pass

    refresh = RefreshToken.for_user(user)
    return Response({
        "user": {"id": user.id, "username": user.username},
        "access": str(refresh.access_token),
        "refresh": str(refresh),
    }, status=status.HTTP_201_CREATED)


@api_view(["POST"])
@permission_classes([AllowAny])
def api_login(request):
    """POST /api/auth/login/ - returns JWT tokens for valid credentials.

    Expected JSON: {username, password}
    """
    User = get_user_model()
    data = request.data or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""

    if not username or not password:
        return Response({"error": "username and password required"}, status=status.HTTP_400_BAD_REQUEST)

    try:
        user = User.objects.get(username__iexact=username)
    except User.DoesNotExist:
        return Response({"error": "invalid credentials"}, status=status.HTTP_401_UNAUTHORIZED)

    if not user.check_password(password):
        return Response({"error": "invalid credentials"}, status=status.HTTP_401_UNAUTHORIZED)

    refresh = RefreshToken.for_user(user)
    return Response({"user": {"id": user.id, "username": user.username}, "access": str(refresh.access_token), "refresh": str(refresh)})


@api_view(["POST"])
@permission_classes([AllowAny])
def api_logout(request):
    """POST /api/auth/logout/ - client should discard tokens. This endpoint always returns 204.
    (Blacklisting refresh tokens is optional and not implemented here.)
    """
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(["GET"]) 
@permission_classes([IsAuthenticated])
def api_me(request):
    """GET /api/auth/me/ - return current user + profile information."""
    user = request.user
    profile = getattr(user, "profile", None)
    return Response({
        "id": user.id,
        "username": user.username,
        "display_name": getattr(profile, "display_name", ""),
        "avatar_url": getattr(profile, "avatar_url", ""),
        "preferences": getattr(profile, "preferences", {}),
    })


@api_view(["PUT"]) 
@permission_classes([IsAuthenticated])
def api_profile(request):
    """PUT /api/auth/profile/ - update current user's profile fields."""
    user = request.user
    profile = getattr(user, "profile", None)
    if profile is None:
        return Response({"error": "profile not found"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

    data = request.data or {}
    display_name = data.get("display_name")
    avatar_url = data.get("avatar_url")
    preferences = data.get("preferences")

    changed = False
    if isinstance(display_name, str):
        profile.display_name = display_name.strip()
        changed = True
    if isinstance(avatar_url, str):
        profile.avatar_url = avatar_url.strip()
        changed = True
    if isinstance(preferences, dict):
        profile.preferences.update(preferences)
        changed = True

    if changed:
        profile.save()

    return Response({
        "id": user.id,
        "username": user.username,
        "display_name": profile.display_name,
        "avatar_url": profile.avatar_url,
        "preferences": profile.preferences,
    })

    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    data = request.data or {}
    title = data.get("title")
    title = title.strip() if isinstance(title, str) and title.strip() else "Council session"

    # Create session; bind to authenticated user when present
    s = ChatSession.objects.create(title=title, user=user if getattr(user, "is_authenticated", False) else None)
    return JsonResponse({"session": {"id": str(s.id), "title": s.title, "createdAtIso": _dt_iso(s.created_at)}})


def db_session_messages(request, session_id):
    """GET /api/db/sessions/<uuid>/messages/ - DB message history ordered by created_at.

    Access control: sessions owned by a user are only readable by that user (or superuser).
    """
    if request.method != "GET":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    sid = _parse_uuid_str(str(session_id))
    if not sid:
        return JsonResponse({"error": "invalid session id"}, status=400)

    council_type = request.GET.get("councilType")
    council_type = council_type.strip().lower() if isinstance(council_type, str) else ""
    if council_type not in {"", "general", "math"}:
        return JsonResponse({"error": "invalid councilType"}, status=400)

    try:
        s = ChatSession.objects.get(id=sid)
    except Exception:
        return JsonResponse({"error": "session not found"}, status=404)

    # Access control: sessions owned by a user are only readable by that user (or superuser).
    # Exception: allow anonymous reads when requesting councilType=general (public general messages).
    user = getattr(request, "user", None)
    if s.user is not None and council_type != "general" and not (user and getattr(user, "is_authenticated", False) and (user == s.user or getattr(user, "is_superuser", False))):
        return JsonResponse({"error": "forbidden"}, status=403)

    qs = ChatMessage.objects.filter(session=s).order_by("created_at")
    if council_type:
        # councilType is stored in metrics to avoid schema migrations.
        qs = qs.filter(metrics__councilType=council_type)
    items = []
    for m in qs[:5000]:
        metrics = m.metrics if isinstance(m.metrics, dict) else {}
        items.append(
            {
                "id": str(m.id),
                "sessionId": str(s.id),
                "role": m.role,
                "modelId": m.model_id,
                "modelTag": m.model_tag,
                "createdAtIso": _dt_iso(m.created_at),
                "text": m.text or "",
                "verdict": m.verdict,
                "metrics": metrics,
                "councilType": metrics.get("councilType") if isinstance(metrics.get("councilType"), str) else None,
            }
        )

    return JsonResponse(
        {
            "session": {"id": str(s.id), "title": s.title, "createdAtIso": _dt_iso(s.created_at)},
            "messages": items,
        }
    )

# Image generation runs via a local SD backend (Automatic1111 by default).
# This keeps the project fully offline while Ollama remains used for text + vision.
IMAGE_GEN_BACKEND = os.getenv("PAKNA_IMAGE_GEN_BACKEND", "a1111").strip().lower()  # a1111|disabled
A1111_BASE_URL = os.getenv("PAKNA_A1111_BASE_URL", "http://127.0.0.1:7860").strip()

# Optional additional image backends (HTTP).
# These are expected to be OpenAI Images API compatible (POST /v1/images/generations returning b64_json).
Z_IMAGE_TURBO_BASE_URL = os.getenv("PAKNA_Z_IMAGE_TURBO_URL", "").strip()
Z_IMAGE_TURBO_API_KEY = os.getenv("PAKNA_Z_IMAGE_TURBO_API_KEY", "").strip()
OVIS_IMAGE_7B_BASE_URL = os.getenv("PAKNA_OVIS_IMAGE_7B_URL", "").strip()
OVIS_IMAGE_7B_API_KEY = os.getenv("PAKNA_OVIS_IMAGE_7B_API_KEY", "").strip()

# Image council defaults.
IMAGE_COUNCIL_SD_MODEL = os.getenv("PAKNA_IMAGE_COUNCIL_SD_MODEL", "stable-diffusion:xl").strip() or "stable-diffusion:xl"
IMAGE_COUNCIL_JUDGE_MODEL = os.getenv("PAKNA_IMAGE_COUNCIL_JUDGE_MODEL", "").strip()

# Optional: auto-start Automatic1111 when needed.
# Autostart is enabled when explicitly turned on, OR when a local webui install is discoverable.
# Users can explicitly disable it with PAKNA_A1111_AUTOSTART=0/false/off.
_AUTOSTART_RAW = os.getenv("PAKNA_A1111_AUTOSTART", "").strip().lower()
_AUTOSTART_EXPLICIT: bool | None
if _AUTOSTART_RAW in {"1", "true", "yes", "on"}:
    _AUTOSTART_EXPLICIT = True
elif _AUTOSTART_RAW in {"0", "false", "no", "off"}:
    _AUTOSTART_EXPLICIT = False
else:
    _AUTOSTART_EXPLICIT = None
A1111_WEBUI_DIR = os.getenv("PAKNA_A1111_WEBUI_DIR", "").strip()
A1111_START_ARGS_RAW = os.getenv("PAKNA_A1111_START_ARGS", "--api").strip() or "--api"
A1111_START_WAIT_S = float(os.getenv("PAKNA_A1111_START_WAIT_S", "30").strip() or "30")
_A1111_LOG_FILE = os.getenv("PAKNA_A1111_LOG_FILE", "").strip()

_DEFAULT_A1111_LOG_FILE = str(Path(__file__).resolve().parents[1] / "a1111.log")

_DISCOVERED_A1111_WEBUI_DIR = None if _AUTOSTART_EXPLICIT is False else None
if _AUTOSTART_EXPLICIT is not False:
    try:
        _DISCOVERED_A1111_WEBUI_DIR = None
        # Discover at import time so we can decide whether autostart should be enabled by default.
        # This is cheap (a few os.path checks) and makes health diagnostics deterministic.
        _DISCOVERED_A1111_WEBUI_DIR = None  # set below after function definition is available
    except Exception:
        _DISCOVERED_A1111_WEBUI_DIR = None


def _a1111_autostart_enabled() -> bool:
    if _AUTOSTART_EXPLICIT is False:
        return False
    if _AUTOSTART_EXPLICIT is True:
        return True
    # Default behavior when unset: enable if a webui dir is configured or discoverable.
    return bool(A1111_WEBUI_DIR or _discover_a1111_webui_dir())

_A1111_PROC: subprocess.Popen | None = None
_A1111_START_LOCK = Lock()
_A1111_LAST_START_ERROR: str | None = None


def _a1111_is_local_url(url: str) -> bool:
    try:
        u = urllib.parse.urlparse(url)
        host = (u.hostname or "").strip().lower()
        return host in {"127.0.0.1", "localhost"}
    except Exception:
        return False


def _a1111_autostart_status() -> dict:
    """Return autostart configuration + why it is (not) available."""
    enabled = bool(_a1111_autostart_enabled())
    url = A1111_BASE_URL
    local = _a1111_is_local_url(url)
    configured_dir = bool(A1111_WEBUI_DIR)
    discovered_dir = _discover_a1111_webui_dir()
    has_dir = configured_dir or bool(discovered_dir)

    reason = "ok"
    hint = ""
    if not enabled:
        reason = "disabled"
        hint = "Enable autostart with PAKNA_A1111_AUTOSTART=1 or set PAKNA_A1111_WEBUI_DIR"
    elif IMAGE_GEN_BACKEND != "a1111":
        reason = "backend_not_a1111"
    elif not local:
        reason = "non_local_url"
        hint = "Autostart only works for localhost/127.0.0.1 A1111_BASE_URL"
    elif not has_dir:
        reason = "missing_webui_dir"
        hint = "Set PAKNA_A1111_WEBUI_DIR to your stable-diffusion-webui folder"

    return {
        "enabled": enabled,
        "reason": reason,
        "hint": hint,
        "localUrl": local,
        "baseUrl": url,
        "configuredWebuiDir": A1111_WEBUI_DIR or "",
        "discoveredWebuiDir": discovered_dir or "",
        "waitSeconds": A1111_START_WAIT_S,
        "logFile": _A1111_LOG_FILE or _DEFAULT_A1111_LOG_FILE,
    }


def _discover_a1111_webui_dir() -> str | None:
    """Try common install paths for stable-diffusion-webui."""
    candidates = [
        os.path.expanduser("~/stable-diffusion-webui"),
        os.path.expanduser("~/Desktop/stable-diffusion-webui"),
        os.path.expanduser("~/Documents/stable-diffusion-webui"),
        os.path.expanduser("~/Downloads/stable-diffusion-webui"),
    ]
    for p in candidates:
        try:
            if not os.path.isdir(p):
                continue
            if os.path.exists(os.path.join(p, "webui.sh")) or os.path.exists(os.path.join(p, "webui.bat")):
                return p
        except Exception:
            continue
    return None


def _maybe_autostart_a1111() -> dict:
    """Best-effort launcher for Automatic1111.

    This is optional and only works when A1111 is installed locally and
    PAKNA_A1111_WEBUI_DIR points to its folder.
    """
    global _A1111_PROC, _A1111_LAST_START_ERROR

    if not _a1111_autostart_enabled():
        return {"enabled": False, "started": False}
    if IMAGE_GEN_BACKEND != "a1111":
        return {"enabled": True, "started": False, "reason": "backend_not_a1111"}
    if not _a1111_is_local_url(A1111_BASE_URL):
        return {"enabled": True, "started": False, "reason": "non_local_url"}
    webui_dir = A1111_WEBUI_DIR
    if not webui_dir:
        webui_dir = _discover_a1111_webui_dir() or ""
    if not webui_dir:
        return {
            "enabled": True,
            "started": False,
            "reason": "missing_webui_dir",
            "hint": "Set PAKNA_A1111_WEBUI_DIR to your stable-diffusion-webui folder",
        }

    with _A1111_START_LOCK:
        if _A1111_PROC is not None and _A1111_PROC.poll() is None:
            return {"enabled": True, "started": False, "running": True}

        webui_sh = os.path.join(webui_dir, "webui.sh")
        webui_bat = os.path.join(webui_dir, "webui.bat")
        cmd: list[str]

        if os.path.exists(webui_sh):
            # Use bash to avoid relying on executable bit.
            cmd = ["bash", "webui.sh"]
        elif os.path.exists(webui_bat):
            cmd = [webui_bat]
        else:
            _A1111_LAST_START_ERROR = "Could not find webui.sh or webui.bat in the configured webui dir"
            return {"enabled": True, "started": False, "error": _A1111_LAST_START_ERROR, "webuiDir": webui_dir}

        # Ensure API is enabled.
        args = [a for a in A1111_START_ARGS_RAW.split() if a.strip()]
        if "--api" not in args:
            args = ["--api", *args]

        try:
            _A1111_LAST_START_ERROR = None

            # Important: don't inherit the Django/Poetry/venv context.
            # A1111's webui.sh will refuse to create its own venv if VIRTUAL_ENV is set,
            # and that can force it onto an incompatible Python.
            child_env = dict(os.environ)
            # Also drop COMMANDLINE_ARGS; otherwise user shell flags can leak into the
            # A1111 launch and cause confusing device/backend issues.
            for k in ["VIRTUAL_ENV", "PYTHONHOME", "PYTHONPATH", "COMMANDLINE_ARGS"]:
                child_env.pop(k, None)

            # Prefer a known-compatible Python if available. webui.sh defaults to python3.10
            # and then falls back to python3, which may be too new on some systems.
            python_cmd_override = os.getenv("PAKNA_A1111_PYTHON_CMD", "").strip()
            if not python_cmd_override:
                for cand in ["python3.11", "python3.10", "python3.12", "python3"]:
                    if shutil.which(cand):
                        python_cmd_override = cand
                        break
            if python_cmd_override:
                # webui.sh reads this as a normal shell variable (inherited from env).
                child_env["python_cmd"] = python_cmd_override

            stdout = subprocess.DEVNULL
            stderr = subprocess.DEVNULL
            log_path = _A1111_LOG_FILE
            if not log_path:
                log_path = _DEFAULT_A1111_LOG_FILE
            try:
                log_fh = open(log_path, "ab", buffering=0)
                stdout = log_fh
                stderr = log_fh
            except Exception:
                log_fh = None

            _A1111_PROC = subprocess.Popen(
                [*cmd, *args],
                cwd=webui_dir,
                stdout=stdout,
                stderr=stderr,
                start_new_session=True,
                env=child_env,
            )
            return {
                "enabled": True,
                "started": True,
                "pid": _A1111_PROC.pid,
                "webuiDir": webui_dir,
                "logFile": log_path,
                **({"pythonCmd": python_cmd_override} if python_cmd_override else {}),
            }
        except Exception as exc:
            _A1111_LAST_START_ERROR = str(exc)
            return {"enabled": True, "started": False, "error": _A1111_LAST_START_ERROR}

# Prompt compression: turn (vision summary + council final) into a short, concrete SD prompt.
# Defaults to a small local model from the repo's default set.
IMAGE_PROMPT_COMPRESS_ENABLED = os.getenv("PAKNA_IMAGE_PROMPT_COMPRESS", "1").strip().lower() not in {"0", "false", "no", "off"}
IMAGE_PROMPT_COMPRESS_MODEL = os.getenv("PAKNA_IMAGE_PROMPT_COMPRESS_MODEL", "tinyllama:1.1b").strip() or "tinyllama:1.1b"


def _normalize_image_preset(preset: object) -> str:
    p = (preset or "").strip().lower() if isinstance(preset, str) else ""
    if p in {"quality", "hq", "high"}:
        return "quality"
    return "fast"


def _image_preset_defaults(preset: str, model_tag: str | None = None) -> dict:
    """Default txt2img tuning values.

    These defaults are aimed at producing *clear* SDXL Base results offline via A1111.
    They are model-aware (SDXL prefers 1024px; SD 1.x prefers 512px).
    """
    mt = (model_tag or "").strip().lower()
    is_xl = ":xl" in mt or mt.endswith("-xl") or "sdxl" in mt
    base_w = 1024 if is_xl else 512
    base_h = 1024 if is_xl else 512

    # A1111 sampler names vary by install; this is commonly available and tends to be sharp.
    sampler = "DPM++ 2M Karras"

    if preset == "quality":
        return {
            "steps": 35 if is_xl else 28,
            "cfgScale": 6.5 if is_xl else 7.0,
            "samplerName": sampler,
            "width": base_w,
            "height": base_h,
            "timeoutMs": 600_000,
        }

    # fast
    return {
        "steps": 22 if is_xl else 18,
        "cfgScale": 5.8 if is_xl else 6.5,
        "samplerName": sampler,
        "width": 832 if is_xl else base_w,
        "height": 832 if is_xl else base_h,
        "timeoutMs": 600_000,
    }


def _compress_sd_prompt_via_ollama(
    *,
    vision_summary: str | None,
    final_answer: str | None,
    model_tag: str | None = None,
) -> str | None:
    """Use a small Ollama model to compress text into a short, concrete SD prompt.

    Target: ~15–30 words, visual nouns, camera/lighting, no abstract reasoning.
    Returns None on failure.
    """
    if not IMAGE_PROMPT_COMPRESS_ENABLED:
        return None

    vs = (vision_summary or "").strip()
    fa = (final_answer or "").strip()
    if not vs and not fa:
        return None

    model = (model_tag or "").strip() or IMAGE_PROMPT_COMPRESS_MODEL

    instruction = (
        "You write Stable Diffusion prompts.\n"
        "Task: convert the input into ONE short, concrete, highly visual prompt.\n"
        "Rules:\n"
        "- Output ONLY the prompt (no markdown, no quotes, no bullet points).\n"
        "- 15 to 30 words total.\n"
        "- Use concrete nouns and adjectives (scene, subject, setting).\n"
        "- Include camera/shot + lighting (e.g., wide shot, close-up, cinematic lighting).\n"
        "- Avoid abstract words like: represent, symbolizes, suggests, concept, metaphor, narrative.\n"
        "- No safety/policy text.\n\n"
        f"VISION_SUMMARY:\n{vs}\n\n"
        f"COUNCIL_FINAL_ANSWER:\n{fa}\n"
    )

    # Keep this snappy; image generation should not hang on prompt compression.
    out = _ollama_generate_safe(model=model, prompt=instruction, options={"num_predict": NUM_PREDICT_COMPRESS}, timeout_s=12)
    if out.get("ok") is not True:
        return None

    text = (out.get("text") or "").strip()
    if not text:
        return None
    # Normalize and enforce length.
    text = " ".join(text.split())
    if text.lower().startswith("prompt:"):
        text = text.split(":", 1)[1].strip()
    if (text.startswith('"') and text.endswith('"')) or (text.startswith("'") and text.endswith("'")):
        text = text[1:-1].strip()
    words = [w for w in text.split() if w.strip()]
    if len(words) < 8:
        return None
    if len(words) > 30:
        words = words[:30]
    return " ".join(words).strip() or None

# Optional mapping from UI model tags to A1111 checkpoint names.
# Example: export PAKNA_IMAGE_MODEL_MAP='{"stable-diffusion:xl":"sd_xl_base_1.0.safetensors"}'
_IMAGE_MODEL_MAP_RAW = os.getenv("PAKNA_IMAGE_MODEL_MAP", "").strip()
try:
    IMAGE_MODEL_MAP = json.loads(_IMAGE_MODEL_MAP_RAW) if _IMAGE_MODEL_MAP_RAW else {}
except Exception:
    IMAGE_MODEL_MAP = {}


def _build_sd_prompt_from_vision_and_final(vision_summary: str | None, final_answer: str | None) -> str:
    """Best-effort conversion from (vision summary + council final) to a short, visual SD prompt.

    This is intentionally deterministic (no extra model calls) so the "camera → council → image"
    chain doesn't add more Ollama latency.
    """

    def _clean(s: str) -> str:
        out = " ".join((s or "").split())
        return out.strip()

    vs = _clean(vision_summary or "")
    fa = _clean(final_answer or "")

    # Keep the prompt short and visual; avoid long policy/explanation content.
    chunks: list[str] = []
    if vs:
        chunks.append(vs)
    if fa:
        chunks.append(fa)

    base = _clean(" ".join(chunks))
    if not base:
        return "A realistic photo of the scene, cinematic lighting, high detail"

    # Truncate aggressively to keep A1111 prompt sizes reasonable.
    return base[:420]


def _http_get_json(url: str, timeout_s: int = 30) -> dict:
    req = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        data = json.loads(raw) if raw else {}
        return data if isinstance(data, dict) else {}


def _http_post_json(url: str, payload: dict, timeout_s: int = 600) -> dict:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        out = json.loads(raw) if raw else {}
        return out if isinstance(out, dict) else {}


def _http_post_json_headers(url: str, payload: dict, headers: dict[str, str] | None = None, timeout_s: int = 600) -> dict:
    data = json.dumps(payload).encode("utf-8")
    h: dict[str, str] = {"Content-Type": "application/json", "Accept": "application/json"}
    if headers:
        for k, v in headers.items():
            if isinstance(k, str) and isinstance(v, str) and k.strip() and v.strip():
                h[k] = v
    req = urllib.request.Request(url, data=data, headers=h, method="POST")
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        out = json.loads(raw) if raw else {}
        return out if isinstance(out, dict) else {}


def _normalize_openai_images_endpoint(base_url: str) -> str:
    u = (base_url or "").strip()
    if not u:
        return ""
    u = u.rstrip("/")
    low = u.lower()
    if low.endswith("/v1/images/generations"):
        return u
    if low.endswith("/v1"):
        return f"{u}/images/generations"
    return f"{u}/v1/images/generations"


def _openai_images_generate(
    *,
    base_url: str,
    api_key: str | None,
    prompt: str,
    negative_prompt: str | None,
    width: int | None,
    height: int | None,
    num_images: int,
    seed: int | None,
    timeout_s: int,
) -> list[str]:
    """Return list of data URLs via an OpenAI-compatible Images API."""
    endpoint = _normalize_openai_images_endpoint(base_url)
    if not endpoint:
        raise RuntimeError("Image backend URL not configured")

    w = int(width) if isinstance(width, int) else 1024
    h = int(height) if isinstance(height, int) else 1024
    w = max(64, min(2048, w))
    h = max(64, min(2048, h))
    size = f"{w}x{h}"

    payload: dict = {
        "prompt": (prompt or "").strip(),
        "n": int(max(1, min(4, int(num_images)))),
        "size": size,
        "response_format": "b64_json",
    }

    # Some providers accept extensions; harmless if ignored.
    if negative_prompt and negative_prompt.strip():
        payload["negative_prompt"] = negative_prompt.strip()
    if seed is not None:
        payload["seed"] = int(seed)

    headers: dict[str, str] = {}
    if isinstance(api_key, str) and api_key.strip():
        headers["Authorization"] = f"Bearer {api_key.strip()}"

    out = _http_post_json_headers(endpoint, payload, headers=headers, timeout_s=timeout_s)
    data = out.get("data")
    if not isinstance(data, list) or not data:
        raise RuntimeError("Image backend returned no images")

    results: list[str] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        b64 = item.get("b64_json")
        if isinstance(b64, str) and b64.strip():
            results.append(f"data:image/png;base64,{b64.strip()}")

    if not results:
        raise RuntimeError("Image backend returned an unsupported format (expected b64_json)")
    return results


def _normalize_openai_images_edits_endpoint(base_url: str) -> str:
    u = (base_url or "").strip()
    if not u:
        return ""
    u = u.rstrip("/")
    low = u.lower()
    if low.endswith("/v1/images/edits"):
        return u
    if low.endswith("/v1"):
        return f"{u}/images/edits"
    return f"{u}/v1/images/edits"


def _http_post_multipart(
    url: str,
    *,
    fields: dict[str, str],
    files: list[tuple[str, str, bytes, str]],
    headers: dict[str, str] | None = None,
    timeout_s: int = 600,
) -> dict:
    """POST multipart/form-data, returning decoded JSON dict."""

    boundary = f"----PaknaBoundary{uuid.uuid4().hex}"

    def part_header(name: str, value: str) -> bytes:
        return (
            f"--{boundary}\r\n"
            f"Content-Disposition: form-data; name=\"{name}\"\r\n\r\n"
            f"{value}\r\n"
        ).encode("utf-8")

    body = bytearray()
    for k, v in (fields or {}).items():
        if not isinstance(k, str) or not isinstance(v, str):
            continue
        body += part_header(k, v)

    for field_name, filename, data, mime in files:
        if not isinstance(field_name, str) or not isinstance(filename, str) or not isinstance(data, (bytes, bytearray)):
            continue
        mime_type = mime if isinstance(mime, str) and mime.strip() else "application/octet-stream"
        body += (
            f"--{boundary}\r\n"
            f"Content-Disposition: form-data; name=\"{field_name}\"; filename=\"{filename}\"\r\n"
            f"Content-Type: {mime_type}\r\n\r\n"
        ).encode("utf-8")
        body += bytes(data)
        body += b"\r\n"

    body += f"--{boundary}--\r\n".encode("utf-8")

    h: dict[str, str] = {"Content-Type": f"multipart/form-data; boundary={boundary}", "Accept": "application/json"}
    if headers:
        for k, v in headers.items():
            if isinstance(k, str) and isinstance(v, str) and k.strip() and v.strip():
                h[k] = v

    req = urllib.request.Request(url, data=bytes(body), headers=h, method="POST")
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        out = json.loads(raw) if raw else {}
        return out if isinstance(out, dict) else {}


def _openai_images_edit(
    *,
    base_url: str,
    api_key: str | None,
    prompt: str,
    image_bytes: bytes,
    image_filename: str,
    num_images: int,
    timeout_s: int,
) -> list[str]:
    """Return list of data URLs via an OpenAI-compatible Images Edits API."""

    endpoint = _normalize_openai_images_edits_endpoint(base_url)
    if not endpoint:
        raise RuntimeError("Image backend URL not configured")

    headers: dict[str, str] = {}
    if isinstance(api_key, str) and api_key.strip():
        headers["Authorization"] = f"Bearer {api_key.strip()}"

    fields: dict[str, str] = {
        "prompt": (prompt or "").strip(),
        "n": str(int(max(1, min(4, int(num_images))))),
        "response_format": "b64_json",
    }
    out = _http_post_multipart(
        endpoint,
        fields=fields,
        files=[("image", image_filename or "image.png", image_bytes, "image/png")],
        headers=headers,
        timeout_s=timeout_s,
    )
    data = out.get("data")
    if not isinstance(data, list) or not data:
        raise RuntimeError("Image backend returned no images")

    results: list[str] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        b64 = item.get("b64_json")
        if isinstance(b64, str) and b64.strip():
            results.append(f"data:image/png;base64,{b64.strip()}")
    if not results:
        raise RuntimeError("Image backend returned an unsupported format (expected b64_json)")
    return results


def _is_image_council_model(model_tag: str) -> bool:
    t = (model_tag or "").strip().lower()
    return t == "image-council" or t.startswith("image-council:")


def _image_model_uses_a1111(model_tag: str) -> bool:
    t = (model_tag or "").strip().lower()
    # Any stable-diffusion:* tag is routed through A1111.
    return t.startswith("stable-diffusion")


def _score_image_with_vision_judge(judge_model: str, prompt: str, image_b64: str, timeout_s: int = 90) -> float | None:
    """Best-effort 0..10 score using an Ollama vision model; returns None on failure."""
    if not judge_model or not _is_vision_model(judge_model):
        return None
    try:
        rubric = (
            "You are scoring how well an image matches a user's prompt. "
            "Return ONLY a single number from 0 to 10 (decimals allowed).\n\n"
            f"Prompt: {prompt.strip()}\n\n"
            "Score:"
        )
        resp = _ollama_generate(judge_model, rubric, options={"temperature": 0}, images_b64=[image_b64], timeout_s=timeout_s)
        txt = (resp.get("response") if isinstance(resp, dict) else "")
        if not isinstance(txt, str):
            return None
        s = txt.strip().split()[0] if txt.strip() else ""
        val = float(s)
        return max(0.0, min(10.0, val))
    except Exception:
        return None


def _pick_default_image_judge_model() -> str | None:
    # Prefer explicit override.
    if IMAGE_COUNCIL_JUDGE_MODEL and _is_vision_model(IMAGE_COUNCIL_JUDGE_MODEL):
        return IMAGE_COUNCIL_JUDGE_MODEL

    # Best-effort auto-detect from installed Ollama tags.
    try:
        tags = _ollama_installed_model_tags(timeout_s=1.5)
    except Exception:
        return None

    preferred = [
        "llava:latest",
        "llava",
        "bakllava",
        "moondream",
        "qwen2-vl:latest",
        "qwen2-vl",
    ]
    for p in preferred:
        if p in tags and _is_vision_model(p):
            return p
    for t in tags:
        if _is_vision_model(t):
            return t
    return None


def _a1111_checkpoint_from_ui_model(ui_model: str) -> str | None:
    """Map frontend model tag (e.g. stable-diffusion:xl) to an A1111 checkpoint name."""
    tag = (ui_model or "").strip()
    if not tag:
        return None

    mapped = IMAGE_MODEL_MAP.get(tag)
    if isinstance(mapped, str) and mapped.strip():
        return mapped.strip()

    low = tag.lower()
    if "stable-diffusion:xl" in low or "sdxl" in low or low.endswith(":xl"):
        # Best-effort: many setups name the XL checkpoint "sdxl".
        return "sdxl"

    # For stable-diffusion:latest, use whatever default checkpoint A1111 is configured with.
    if "stable-diffusion:latest" in low or "stable-diffusion" in low:
        return None

    # Allow passing a raw checkpoint name directly.
    return tag


def _classify_url_error(exc: Exception) -> dict:
    """Normalize urllib/socket errors into a readable shape for API clients."""
    # urllib wraps a lot of OS/network errors in URLError.
    if isinstance(exc, urllib.error.HTTPError):
        try:
            body_txt = exc.read().decode("utf-8", errors="replace")
        except Exception:
            body_txt = ""
        return {
            "kind": "http_error",
            "message": f"HTTP {exc.code}",
            "details": body_txt.strip()[:2000],
        }

    if isinstance(exc, urllib.error.URLError):
        reason = getattr(exc, "reason", None)
        # Often: ConnectionRefusedError / socket.timeout
        if isinstance(reason, ConnectionRefusedError):
            return {
                "kind": "connection_refused",
                "message": "Connection refused",
                "details": str(reason),
            }
        if isinstance(reason, socket.timeout):
            return {
                "kind": "timeout",
                "message": "Timed out",
                "details": str(reason),
            }
        msg = str(reason) if reason is not None else str(exc)
        low = msg.lower()
        if "timed out" in low:
            kind = "timeout"
        elif "refused" in low or "errno 61" in low or "errno 111" in low:
            kind = "connection_refused"
        else:
            kind = "unreachable"
        return {
            "kind": kind,
            "message": "Backend unreachable" if kind != "timeout" else "Timed out",
            "details": msg,
        }

    if isinstance(exc, socket.timeout):
        return {"kind": "timeout", "message": "Timed out", "details": str(exc)}

    if isinstance(exc, TimeoutError):
        return {"kind": "timeout", "message": "Timed out", "details": str(exc)}

    # Generic exception: prefer the exception text as the message so clients don't
    # get an unhelpful literal "Error".
    msg = str(exc).strip()
    message = msg if msg else "Error"
    # Avoid repeating a tautological message.
    if message.lower() in {"error", "exception"} and msg:
        message = msg
    return {"kind": "error", "message": message[:200] if isinstance(message, str) else "Error", "details": msg}


def _a1111_health_check(timeout_s: float = 2.5) -> dict:
    """Check whether the configured image backend is reachable.

    We intentionally probe a simple GET endpoint (samplers) which should exist when
    Automatic1111 is started with API enabled.
    """
    global _A1111_LAST_START_ERROR
    backend = IMAGE_GEN_BACKEND
    url = A1111_BASE_URL

    if backend == "disabled":
        return {
            "ok": False,
            "status": "down",
            "backend": backend,
            "url": url,
            "error": "Image generation is disabled on the server",
        }

    if backend != "a1111":
        return {
            "ok": False,
            "status": "down",
            "backend": backend,
            "url": url,
            "error": f"Unsupported image backend: {backend}",
        }

    try:
        data = _http_get_json(f"{url}/sdapi/v1/samplers", timeout_s=int(max(1, timeout_s)))
        # A1111 returns a list for samplers.
        if isinstance(data, dict) and data:
            # Some proxies may wrap; still count as OK.
            return {"ok": True, "status": "ok", "backend": backend, "url": url}
        # If json parsing forced dict, fall back to another endpoint.
        _http_get_json(f"{url}/sdapi/v1/options", timeout_s=int(max(1, timeout_s)))
        return {"ok": True, "status": "ok", "backend": backend, "url": url}
    except Exception as exc:
        # Always include autostart diagnostics.
        auto_status = _a1111_autostart_status()

        # If enabled, try to start A1111 then re-check.
        auto = _maybe_autostart_a1111() if auto_status.get("enabled") else {"enabled": False, "started": False}
        if auto_status.get("enabled") and auto.get("started"):
            # Poll until up (A1111 can take a while to load models).
            deadline = time.time() + max(0.0, float(A1111_START_WAIT_S))
            last_exc: Exception | None = None
            while time.time() < deadline:
                try:
                    _http_get_json(f"{url}/sdapi/v1/samplers", timeout_s=int(max(1, timeout_s)))
                    return {
                        "ok": True,
                        "status": "ok",
                        "backend": backend,
                        "url": url,
                        "autostart": {**auto_status, **(auto if isinstance(auto, dict) else {})},
                    }
                except Exception as e:
                    last_exc = e
                    time.sleep(1.0)

            # Timed out waiting.
            if last_exc is not None:
                _A1111_LAST_START_ERROR = f"Started A1111 but API did not become ready within {A1111_START_WAIT_S:.0f}s"

            # If we launched A1111 but it isn't ready yet, return a clearer message than
            # raw connection errors (first run often installs dependencies).
            return {
                "ok": False,
                "status": "starting",
                "backend": backend,
                "url": url,
                "error": "Starting Automatic1111",
                "details": "A1111 was launched but the API is not ready yet. Check the log file for install/runtime errors.",
                "hint": f"Open the log at {(_A1111_LOG_FILE or _DEFAULT_A1111_LOG_FILE)}. If this is first run, installation can take a few minutes. You can increase PAKNA_A1111_START_WAIT_S.",
                "autostart": {**auto_status, **(auto if isinstance(auto, dict) else {})},
                **({"autostartError": _A1111_LAST_START_ERROR} if _A1111_LAST_START_ERROR else {}),
            }

        info = _classify_url_error(exc)
        hint = "Start Automatic1111 with API enabled (webui --api) and ensure it's reachable"
        return {
            "ok": False,
            "status": "down",
            "backend": backend,
            "url": url,
            "error": info.get("message") or "Image backend unreachable",
            "details": info.get("details"),
            "kind": info.get("kind"),
            "hint": f"{hint} on {url}",
            "autostart": {**auto_status, **(auto if isinstance(auto, dict) else {})},
            **({"autostartError": _A1111_LAST_START_ERROR} if _A1111_LAST_START_ERROR else {}),
        }


def _extract_image_progress(obj: dict) -> dict | None:
    """Normalize progress payloads for SSE.

    For A1111 /sdapi/v1/progress, progress is float 0..1.
    """
    if not isinstance(obj, dict):
        return None
    prog = obj.get("progress")
    if isinstance(prog, (int, float)):
        out: dict = {"status": "progress", "pct": float(prog)}
        eta = obj.get("eta_relative")
        if isinstance(eta, (int, float)):
            out["etaSeconds"] = float(eta)
        return out
    return None


def _start_image_generation_thread(
    q: Queue[tuple[str, dict] | None],
    model: str,
    prompt: str,
    negative_prompt: str | None,
    init_image_data_url: str | None,
    init_image_path: str | None,
    denoising_strength: float | None,
    seed: int | None,
    num_images: int,
    steps: int | None,
    width: int | None,
    height: int | None,
    cfg_scale: float | None,
    sampler_name: str | None,
    timeout_ms: int,
) -> None:
    def producer() -> None:
        started_at_ms = time.perf_counter() * 1000.0
        deadline = time.time() + max(5.0, float(timeout_ms) / 1000.0)

        def emit(evt: str, data: dict) -> None:
            q.put((evt, data))

        try:
            emit("start", {"model": model})

            final_prompt = (prompt or "").strip()

            def gen_a1111(ui_model: str, n_imgs: int, init_data_url: str | None, denoise_override: float | None = None) -> list[str]:
                if IMAGE_GEN_BACKEND == "disabled":
                    raise RuntimeError("Image generation is disabled on the server")
                if IMAGE_GEN_BACKEND != "a1111":
                    raise RuntimeError(f"Unsupported image backend: {IMAGE_GEN_BACKEND}")

                # Fail fast if A1111 is down.
                hc = _a1111_health_check(timeout_s=2.5)
                if hc.get("ok") is not True:
                    raise RuntimeError(hc.get("error") or "Image backend unreachable")

                checkpoint = _a1111_checkpoint_from_ui_model(ui_model)

                init_b64: str | None = None
                if init_data_url and str(init_data_url).strip():
                    init_b64 = _parse_image_data_url(init_data_url)
                    if not init_b64:
                        raise RuntimeError("Invalid init image (expected a data URL)")
                elif init_image_path and str(init_image_path).strip():
                    p = _resolve_vision_temp_image_path(init_image_path)
                    if not p:
                        raise RuntimeError("Invalid init image path")
                    init_b64 = encode_image_to_base64(p)

                # A1111 returns images at end; stream progress by polling /progress.
                done_flag = {"done": False}
                result_holder: dict[str, object] = {}

                def poll_progress() -> None:
                    time.sleep(0.25)
                    while not done_flag["done"]:
                        if time.time() > deadline:
                            break
                        try:
                            data = _http_get_json(
                                f"{A1111_BASE_URL}/sdapi/v1/progress?skip_current_image=true",
                                timeout_s=10,
                            )
                            prog = _extract_image_progress(data)
                            if prog:
                                emit("progress", {"model": model, **prog})
                        except Exception:
                            pass
                        time.sleep(0.75)

                poller = Thread(target=poll_progress, daemon=True)
                poller.start()

                try:
                    payload: dict = {
                        "prompt": final_prompt,
                        "batch_size": int(max(1, min(4, int(n_imgs)))),
                    }

                    # If an init image is provided, use img2img instead of txt2img.
                    endpoint = f"{A1111_BASE_URL}/sdapi/v1/txt2img"
                    if init_b64:
                        endpoint = f"{A1111_BASE_URL}/sdapi/v1/img2img"
                        payload["init_images"] = [init_b64]
                        # Reasonable default for "modify" while preserving structure.
                        ds_in = denoise_override if isinstance(denoise_override, (int, float)) else denoising_strength
                        ds = float(ds_in) if isinstance(ds_in, (int, float)) else 0.60
                        payload["denoising_strength"] = max(0.05, min(0.95, ds))

                    if negative_prompt and negative_prompt.strip():
                        payload["negative_prompt"] = negative_prompt.strip()
                    if seed is not None:
                        payload["seed"] = int(seed)
                    if isinstance(steps, int):
                        payload["steps"] = int(steps)
                    if isinstance(width, int):
                        payload["width"] = int(width)
                    if isinstance(height, int):
                        payload["height"] = int(height)
                    if isinstance(cfg_scale, (int, float)):
                        payload["cfg_scale"] = float(cfg_scale)
                    if isinstance(sampler_name, str) and sampler_name.strip():
                        payload["sampler_name"] = sampler_name.strip()
                    if checkpoint:
                        payload["override_settings"] = {"sd_model_checkpoint": checkpoint}

                    out = _http_post_json(
                        endpoint,
                        payload,
                        timeout_s=max(30, int(timeout_ms / 1000)),
                    )
                    result_holder["out"] = out
                finally:
                    done_flag["done"] = True
                    poller.join(timeout=0.5)

                out = result_holder.get("out")
                if not isinstance(out, dict):
                    raise RuntimeError("Image backend returned an invalid response")
                images = out.get("images")
                if not isinstance(images, list) or not images:
                    raise RuntimeError("Image backend returned no images")
                return [f"data:image/png;base64,{s.strip()}" for s in images if isinstance(s, str) and s.strip()]

            def _get_init_image_bytes() -> tuple[bytes, str] | None:
                if init_image_path and str(init_image_path).strip():
                    pth = _resolve_vision_temp_image_path(init_image_path)
                    if not pth:
                        return None
                    return (pth.read_bytes(), pth.name)
                if init_image_data_url and str(init_image_data_url).strip():
                    b64 = _parse_image_data_url(init_image_data_url)
                    if not b64:
                        return None
                    try:
                        return (base64.b64decode(b64), "image.png")
                    except Exception:
                        return None
                return None

            def gen_openai(kind: str, n_imgs: int) -> list[str]:
                init_blob = _get_init_image_bytes()
                if kind == "z-image-turbo":
                    if init_blob:
                        img_bytes, img_name = init_blob
                        return _openai_images_edit(
                            base_url=Z_IMAGE_TURBO_BASE_URL,
                            api_key=Z_IMAGE_TURBO_API_KEY,
                            prompt=final_prompt,
                            image_bytes=img_bytes,
                            image_filename=img_name,
                            num_images=n_imgs,
                            timeout_s=max(10, int(timeout_ms / 1000)),
                        )
                    return _openai_images_generate(
                        base_url=Z_IMAGE_TURBO_BASE_URL,
                        api_key=Z_IMAGE_TURBO_API_KEY,
                        prompt=final_prompt,
                        negative_prompt=negative_prompt,
                        width=width,
                        height=height,
                        num_images=n_imgs,
                        seed=seed,
                        timeout_s=max(10, int(timeout_ms / 1000)),
                    )
                if kind == "ovis-image-7b":
                    if init_blob:
                        img_bytes, img_name = init_blob
                        return _openai_images_edit(
                            base_url=OVIS_IMAGE_7B_BASE_URL,
                            api_key=OVIS_IMAGE_7B_API_KEY,
                            prompt=final_prompt,
                            image_bytes=img_bytes,
                            image_filename=img_name,
                            num_images=n_imgs,
                            timeout_s=max(10, int(timeout_ms / 1000)),
                        )
                    return _openai_images_generate(
                        base_url=OVIS_IMAGE_7B_BASE_URL,
                        api_key=OVIS_IMAGE_7B_API_KEY,
                        prompt=final_prompt,
                        negative_prompt=negative_prompt,
                        width=width,
                        height=height,
                        num_images=n_imgs,
                        seed=seed,
                        timeout_s=max(10, int(timeout_ms / 1000)),
                    )
                raise RuntimeError(f"Unknown image model: {kind}")

            low = (model or "").strip().lower()

            if _is_image_council_model(low):
                # Generate one candidate per backend and pick the best match.
                emit("progress", {"model": model, "status": "council: generating candidates", "pct": 0.05})

                candidates: list[dict] = []

                def add_candidate(source: str, urls: list[str]) -> None:
                    if not urls:
                        return
                    candidates.append({"source": source, "dataUrl": urls[0]})

                # Z-Image-Turbo
                try:
                    emit("progress", {"model": model, "status": "council: z-image-turbo", "pct": 0.15})
                    add_candidate("z-image-turbo", gen_openai("z-image-turbo", 1))
                except Exception as e:
                    emit("progress", {"model": model, "status": f"council: z-image-turbo failed ({str(e)[:80]})", "pct": 0.18})

                # Ovis-Image-7B
                try:
                    emit("progress", {"model": model, "status": "council: ovis-image-7b", "pct": 0.35})
                    add_candidate("ovis-image-7b", gen_openai("ovis-image-7b", 1))
                except Exception as e:
                    emit("progress", {"model": model, "status": f"council: ovis-image-7b failed ({str(e)[:80]})", "pct": 0.38})

                # Stable Diffusion variant (A1111)
                try:
                    emit("progress", {"model": model, "status": f"council: {IMAGE_COUNCIL_SD_MODEL}", "pct": 0.55})
                    if init_image_data_url or init_image_path:
                        # For img2img, generate multiple strengths and let judge pick.
                        strengths = [0.35, 0.55, 0.75]
                        for i, ds in enumerate(strengths):
                            add_candidate(f"{IMAGE_COUNCIL_SD_MODEL} (strength {ds:.2f})", gen_a1111(IMAGE_COUNCIL_SD_MODEL, 1, init_image_data_url, ds))
                            emit("progress", {"model": model, "status": f"council: SD img2img strength {ds:.2f}", "pct": 0.55 + 0.06 * i})
                    else:
                        add_candidate(IMAGE_COUNCIL_SD_MODEL, gen_a1111(IMAGE_COUNCIL_SD_MODEL, 1, None))
                except Exception as e:
                    emit("progress", {"model": model, "status": f"council: SD failed ({str(e)[:80]})", "pct": 0.58})

                if not candidates:
                    raise RuntimeError("Image council failed: no backends produced an image")

                emit("progress", {"model": model, "status": "council: selecting best", "pct": 0.75})

                # Use a vision judge (if available) to rank candidates.
                judge = _pick_default_image_judge_model()
                best = candidates[0]
                best_score = -1.0
                if judge:
                    for cand in candidates:
                        b64 = _parse_image_data_url(cand.get("dataUrl"))
                        if not b64:
                            continue
                        score = _score_image_with_vision_judge(judge, final_prompt, b64, timeout_s=90)
                        if isinstance(score, (int, float)) and float(score) > best_score:
                            best_score = float(score)
                            best = cand
                else:
                    # Heuristic fallback: if prompt mentions typography/text, prefer Ovis.
                    p_low = final_prompt.lower()
                    wants_text = any(k in p_low for k in ["text", "typography", "logo", "poster", "sign", "label", "font", "title"])
                    if wants_text:
                        for cand in candidates:
                            if (cand.get("source") or "").lower() == "ovis-image-7b":
                                best = cand
                                break

                emit("progress", {"model": model, "status": f"council: selected {best.get('source')}", "pct": 0.95})

                emit(
                    "image",
                    {
                        "model": model,
                        "index": 0,
                        "imageIndex": 0,
                        "dataUrl": best.get("dataUrl"),
                        "sourceModel": best.get("source"),
                        **({"judgeModel": judge} if judge else {}),
                        **({"judgeScore": best_score} if best_score >= 0 else {}),
                    },
                )

                emit(
                    "end",
                    {
                        "model": model,
                        "ok": True,
                        "metrics": {"startedAtMs": started_at_ms, "completedAtMs": time.perf_counter() * 1000.0},
                    },
                )
                return

            if low in {"z-image-turbo", "ovis-image-7b"}:
                if init_image_data_url and str(init_image_data_url).strip():
                    raise RuntimeError("Image-to-image is only supported for Stable Diffusion models")
                urls = gen_openai(low, int(num_images))
                if not urls:
                    raise RuntimeError("Image backend returned no images")
                for j, u in enumerate(urls):
                    emit(
                        "image",
                        {
                            "model": model,
                            "index": 0,
                            "imageIndex": j,
                            "dataUrl": u,
                        },
                    )
                emit(
                    "end",
                    {
                        "model": model,
                        "ok": True,
                        "metrics": {"startedAtMs": started_at_ms, "completedAtMs": time.perf_counter() * 1000.0},
                    },
                )
                return

            # Default: Stable Diffusion via A1111.
            if _image_model_uses_a1111(low):
                urls = gen_a1111(model, int(num_images), init_image_data_url)
                emitted = 0
                for j, u in enumerate(urls):
                    emitted += 1
                    emit(
                        "image",
                        {
                            "model": model,
                            "index": 0,
                            "imageIndex": j,
                            "dataUrl": u,
                        },
                    )
                if emitted == 0:
                    raise RuntimeError("Image backend returned empty image payload")
                emit(
                    "end",
                    {
                        "model": model,
                        "ok": True,
                        "metrics": {"startedAtMs": started_at_ms, "completedAtMs": time.perf_counter() * 1000.0},
                    },
                )
                return

            raise RuntimeError(f"Unsupported image model: {model}")
        except Exception as exc:
            info = _classify_url_error(exc)
            details_txt = (info.get("details") or "")
            err = (info.get("message") or "").strip() or "Image generation failed"
            # If the normalized message is still generic, surface the details instead.
            if err.lower() in {"error", "image generation failed"} and details_txt.strip():
                err = details_txt.strip().splitlines()[0][:200]
            hint = None
            if info.get("kind") in {"connection_refused", "unreachable", "timeout"} and _image_model_uses_a1111(model):
                hint = f"Start Automatic1111 with API enabled (webui --api) and ensure it's reachable on {A1111_BASE_URL}"
            emit(
                "image_error",
                {
                    "model": model,
                    "error": err,
                    "details": details_txt[:2000],
                    **({"hint": hint} if hint else {}),
                },
            )
            emit("end", {"model": model, "ok": False, "error": err})
        finally:
            q.put(None)

    Thread(target=producer, daemon=True).start()


def _ollama_generate(
    model: str,
    prompt: str,
    options: dict | None = None,
    images_b64: list[str] | None = None,
    timeout_s: int = 600,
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

    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw)


def _ollama_stream(
    model: str,
    prompt: str,
    options: dict | None = None,
    images_b64: list[str] | None = None,
    timeout_s: int = 600,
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

    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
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


def _ollama_installed_model_tags(timeout_s: float = 1.5) -> set[str]:
    """Return the set of model tags currently installed in Ollama."""

    url = f"{OLLAMA_BASE_URL}/api/tags"
    req = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    data = json.loads(raw)
    if not isinstance(data, dict):
        return set()
    models = data.get("models")
    if not isinstance(models, list):
        return set()
    out: set[str] = set()
    for m in models:
        if not isinstance(m, dict):
            continue
        name = m.get("name")
        if isinstance(name, str) and name.strip():
            out.add(name.strip())
    return out


def _ollama_http_error_user_message(model: str, exc: urllib.error.HTTPError, body_txt: str) -> str:
    """Turn an Ollama HTTPError into a user-facing message."""

    if exc.code == 404:
        # Common Ollama response: {"error":"model 'X' not found"}
        return f"Model not installed: {model}. Run: ollama pull {model}"
    return f"Ollama HTTP {exc.code}"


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


def _resolve_vision_temp_image_path(path_str: object) -> Path | None:
    """Resolve and validate an uploaded image path.

    Only allows files inside the temp upload dir used by /api/vision/upload/.
    """
    if not isinstance(path_str, str):
        return None
    s = path_str.strip()
    if not s:
        return None
    try:
        p = Path(s).expanduser().resolve()
        base = TEMP_IMAGES_DIR.resolve()
        if not p.is_relative_to(base):
            return None
        if not p.exists() or not p.is_file():
            return None
        return p
    except Exception:
        return None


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


def _is_devstral_model(model_tag: str) -> bool:
    """Return True if the model tag indicates Devstral."""
    if not isinstance(model_tag, str):
        return False
    return "devstral" in model_tag.lower()


def _is_memory_low_for_devstral() -> bool:
    """Heuristic memory check for Devstral runs.

    Uses psutil if available; otherwise on macOS falls back to parsing vm_stat and hw.pagesize.
    Returns True when available memory is below the `PAKNA_DEVSTRAL_MIN_FREE_MEM_MB` threshold (default 2800 MB).
    """
    try:
        min_free_mb = int(os.getenv("PAKNA_DEVSTRAL_MIN_FREE_MEM_MB", "2800"))
    except Exception:
        min_free_mb = 2800
    threshold_bytes = int(min_free_mb) * 1024 * 1024

    try:
        import psutil

        vm = psutil.virtual_memory()
        avail = getattr(vm, "available", None)
        if isinstance(avail, (int, float)):
            return int(avail) < threshold_bytes
    except Exception:
        pass

    # macOS fallback (vm_stat + hw.pagesize)
    if sys.platform == "darwin":
        try:
            out = subprocess.check_output(["vm_stat"]).decode("utf-8", errors="replace")
            pagesize = int(subprocess.check_output(["sysctl", "-n", "hw.pagesize"]).strip())
            free_pages = 0
            inactive_pages = 0
            for line in out.splitlines():
                if "Pages free" in line:
                    m = re.search(r"(\d+)", line)
                    if m:
                        free_pages = int(m.group(1))
                if "Pages inactive" in line:
                    m = re.search(r"(\d+)", line)
                    if m:
                        inactive_pages = int(m.group(1))
            avail_bytes = (free_pages + inactive_pages) * int(pagesize)
            return avail_bytes < threshold_bytes
        except Exception:
            pass

    # Unknown platform or unable to determine: assume sufficient memory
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


def _extract_rag_spec(body: object) -> dict | None:
    """Accepts either {rag:{enabled,directoryPath}} or legacy {ragEnabled, ragDirectoryPath}."""
    if not isinstance(body, dict):
        return None

    rag = body.get("rag")
    if isinstance(rag, dict):
        enabled = bool(rag.get("enabled"))
        directory_path = rag.get("directoryPath")
        if enabled and isinstance(directory_path, str) and directory_path.strip():
            return {"enabled": True, "directoryPath": directory_path.strip()}
        return None

    enabled = bool(body.get("ragEnabled"))
    directory_path = body.get("ragDirectoryPath")
    if enabled and isinstance(directory_path, str) and directory_path.strip():
        return {"enabled": True, "directoryPath": directory_path.strip()}
    return None


def _extract_web_spec(body: object) -> dict | None:
    """Accepts either {web:true} or {web:{enabled:true}}."""
    if not isinstance(body, dict):
        return None

    web = body.get("web")
    if web is True:
        return {"enabled": True}
    if isinstance(web, dict) and bool(web.get("enabled")) is True:
        return {"enabled": True}
    return None


def _rag_allowed_roots() -> list[Path]:
    default_allowed_root = Path(settings.BASE_DIR).resolve().parent
    allowed_roots = getattr(settings, "RAG_ALLOWED_ROOTS", [default_allowed_root])
    roots: list[Path] = []
    for p in allowed_roots:
        try:
            roots.append(Path(p).expanduser().resolve())
        except Exception:
            continue
    return roots or [default_allowed_root]


def _resolve_rag_directory(directory_path: str) -> Path:
    incoming = Path(directory_path.strip()).expanduser()
    roots = _rag_allowed_roots()
    default_root = roots[0]

    resolved_dir = (default_root / incoming).resolve() if not incoming.is_absolute() else incoming.resolve()

    if not resolved_dir.exists() or not resolved_dir.is_dir():
        raise FileNotFoundError(f"Directory not found: {resolved_dir}")

    if not any(resolved_dir == root or resolved_dir.is_relative_to(root) for root in roots):
        raise PermissionError("Directory is not allowed")

    return resolved_dir


def _scan_directory_files(resolved_dir: Path, max_files: int = 1000) -> tuple[list[dict], bool]:
    ignore_dir_names = {
        ".git",
        "node_modules",
        "dist",
        "build",
        ".venv",
        "venv",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
    }

    files: list[dict] = []
    truncated = False

    for root, dirs, filenames in os.walk(resolved_dir):
        dirs[:] = [d for d in dirs if d not in ignore_dir_names and not d.startswith(".")]

        for filename in filenames:
            if filename.startswith("."):
                continue
            file_path = Path(root) / filename
            if not file_path.is_file():
                continue
            try:
                size = file_path.stat().st_size
            except Exception:
                continue

            try:
                rel_name = str(file_path.relative_to(resolved_dir))
            except Exception:
                rel_name = file_path.name

            files.append({"name": rel_name, "sizeBytes": size})
            if len(files) >= max_files:
                truncated = True
                break
        if truncated:
            break

    files.sort(key=lambda f: f.get("name") or "")
    return files, truncated


def _attach_rag_context(prompt: str, rag_context: str) -> str:
    if not rag_context.strip():
        return prompt
    return (
        prompt
        + "\n\n"
        + "RAG_CONTEXT (use if relevant; ignore if not):\n"
        + rag_context.strip()
        + "\n"
    )


def _attach_web_context(prompt: str, web_context: str) -> str:
    if not web_context.strip():
        return prompt
    return (
        prompt
        + "\n\n"
        + "WEB_CONTEXT (from DuckDuckGo Instant Answer; may be incomplete):\n"
        + web_context.strip()
        + "\n"
    )


def _flatten_ddg_related(related: object, out: list[dict], limit: int = 8) -> None:
    if len(out) >= limit:
        return
    if isinstance(related, list):
        for item in related:
            if len(out) >= limit:
                return
            _flatten_ddg_related(item, out, limit=limit)
        return

    if not isinstance(related, dict):
        return

    # Some nodes are groups: {Name, Topics:[...]}
    topics = related.get("Topics")
    if isinstance(topics, list) and topics:
        _flatten_ddg_related(topics, out, limit=limit)
        return

    text = related.get("Text")
    url = related.get("FirstURL")
    if isinstance(text, str) and text.strip() and isinstance(url, str) and url.strip():
        out.append({"text": text.strip(), "url": url.strip()})


def _build_web_context_from_query(query: str, max_chars: int = 5000) -> str:
    q = (query or "").strip()
    if not q:
        return ""

    params = {
        "q": q,
        "format": "json",
        "no_html": "1",
        "no_redirect": "1",
        "skip_disambig": "1",
        "t": "pakna-council",
    }
    url = "https://api.duckduckgo.com/?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": "PaknaCouncil/0.1 (+local dev)",
        },
        method="GET",
    )

    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        data = json.loads(raw) if raw else {}
    except Exception:
        return ""

    parts: list[str] = []
    parts.append(f"Query: {q}")

    abstract = data.get("AbstractText")
    if isinstance(abstract, str) and abstract.strip():
        parts.append("\nAbstract:\n" + abstract.strip())

    answer = data.get("Answer")
    if isinstance(answer, str) and answer.strip():
        parts.append("\nAnswer:\n" + answer.strip())

    related_topics: list[dict] = []
    _flatten_ddg_related(data.get("RelatedTopics"), related_topics, limit=8)
    if related_topics:
        lines: list[str] = ["\nRelated topics:"]
        for i, item in enumerate(related_topics, start=1):
            text = item.get("text")
            url2 = item.get("url")
            if not isinstance(text, str) or not isinstance(url2, str):
                continue
            lines.append(f"{i}. {text}\n   {url2}")
        parts.append("\n".join(lines))

    out = "\n".join(parts).strip()
    return out[:max_chars].strip()


def _score_web_context(ctx: str) -> int:
    # Prefer contexts that contain actual content beyond just the Query line.
    s = (ctx or "").strip()
    if not s:
        return 0
    # Heuristic: count non-empty lines excluding the first Query line.
    lines = [ln.strip() for ln in s.splitlines()]
    non_empty = [ln for ln in lines if ln]
    if not non_empty:
        return 0
    # If it's only "Query: ..." it's basically useless.
    if len(non_empty) == 1 and non_empty[0].lower().startswith("query:"):
        return 1
    return len(s)


def _maybe_build_web_context(body: object, fallback_query: str) -> str:
    spec = _extract_web_spec(body)
    if not spec or not bool(spec.get("enabled")):
        return ""

    base = (fallback_query or "").strip()
    queries: list[str] = []
    if base:
        queries.append(base)

    low = base.lower()
    # Currency/exchange-rate queries tend to work better in DDG when phrased like "1 USD to BDT".
    if any(k in low for k in ["usd", "dollar", "exchange rate", "rate"]) and any(
        k in low for k in ["bdt", "taka", "bangladesh"]
    ):
        queries.extend(
            [
                "1 USD to BDT",
                "USD to BDT",
                "USD BDT exchange rate",
                "dollar rate in Bangladesh",
            ]
        )

    best = ""
    best_score = 0
    for q in queries:
        ctx = _build_web_context_from_query(q)
        score = _score_web_context(ctx)
        if score > best_score:
            best = ctx
            best_score = score
        # Good enough: stop early once we have substantial context.
        if best_score >= 1200:
            break

    return best


def _build_rag_context_from_dir(resolved_dir: Path, max_chars: int = 6000) -> str:
    """Read a few small text-like files and return a truncated context block."""

    allowed_exts = {".txt", ".md", ".csv", ".json"}
    max_file_bytes = 200_000
    files, _ = _scan_directory_files(resolved_dir, max_files=200)

    out_parts: list[str] = []
    used = 0

    for f in files:
        name = f.get("name")
        if not isinstance(name, str) or not name:
            continue
        p = (resolved_dir / name).resolve()
        if p.suffix.lower() not in allowed_exts:
            continue

        try:
            raw = p.read_bytes()
        except Exception:
            continue

        if len(raw) > max_file_bytes:
            raw = raw[:max_file_bytes]

        try:
            text = raw.decode("utf-8", errors="replace")
        except Exception:
            continue

        text = text.strip()
        if not text:
            continue

        block = f"FILE: {name}\n{text}\n"
        if used + len(block) > max_chars:
            remaining = max_chars - used
            if remaining > 200:
                out_parts.append(block[:remaining])
                used += min(len(block), remaining)
            break

        out_parts.append(block)
        used += len(block)
        if used >= max_chars:
            break

    return "\n---\n".join(out_parts).strip()


def _maybe_build_rag_context(body: object) -> str:
    spec = _extract_rag_spec(body)
    if not spec:
        return ""
    directory_path = spec.get("directoryPath")
    if not isinstance(directory_path, str) or not directory_path.strip():
        return ""
    try:
        resolved_dir = _resolve_rag_directory(directory_path)
    except Exception:
        return ""
    return _build_rag_context_from_dir(resolved_dir)


def _ollama_generate_safe(
    model: str,
    prompt: str,
    options: dict | None = None,
    images_b64: list[str] | None = None,
    timeout_s: int = 600,
) -> dict:
    start = time.perf_counter()
    try:
        out = _ollama_generate(
            model=model,
            prompt=prompt,
            options=options,
            images_b64=images_b64,
            timeout_s=timeout_s,
        )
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
        "Output ONLY the final answer text (no headings).\n"
        "Do NOT include any of the following in your output: 'CONVERSATION_SO_FAR', 'USER_PROMPT', 'LATEST_USER_MESSAGE', 'User:', 'Council:'.\n"
        "Do NOT restate the conversation; answer the user directly.\n\n"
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

    image_path = body.get("imagePath") or body.get("image_path")
    image_path = image_path.strip() if isinstance(image_path, str) and image_path.strip() else None
    if image_path and not _resolve_vision_temp_image_path(image_path):
        return JsonResponse({"error": "Invalid imagePath"}, status=400)

    vision_summary = body.get("visionSummary")
    vision_summary = vision_summary.strip() if isinstance(vision_summary, str) and vision_summary.strip() else None

    auto_image = body.get("autoImage")
    if auto_image is not None and not isinstance(auto_image, dict):
        return JsonResponse({"error": "autoImage must be an object"}, status=400)

    history = body.get("history")
    models = body.get("models")
    if isinstance(models, str):
        models = [models]
    if models is None:
        models = []
    if not isinstance(models, list):
        return JsonResponse({"error": "models must be a list (or string)"}, status=400)

    models = [m.strip() for m in models if isinstance(m, str) and m.strip()]

    if not prompt and not image_data_url and not image_path:
        return JsonResponse({"error": "prompt is required (or include an image)"}, status=400)
    if not models:
        return JsonResponse({"error": "models is required"}, status=400)

    prompt_with_context = _build_contextual_prompt(prompt, history)

    web_ctx = _maybe_build_web_context(body, fallback_query=prompt)
    if web_ctx:
        prompt_with_context = _attach_web_context(prompt_with_context, web_ctx)

    rag_ctx = _maybe_build_rag_context(body)
    if rag_ctx:
        prompt_with_context = _attach_rag_context(prompt_with_context, rag_ctx)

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
    images_raw = body.get("images")
    images_data_urls: list[str] = []
    if isinstance(images_raw, str):
        images_data_urls = [images_raw.strip()] if images_raw.strip() else []
    elif isinstance(images_raw, list):
        images_data_urls = [s.strip() for s in images_raw if isinstance(s, str) and s.strip()]

    if image_data_url and not images_data_urls:
        images_data_urls = [image_data_url]
    history = body.get("history")
    model = body.get("model")
    models = body.get("models")
    if not model and isinstance(models, list) and models:
        model = models[0]
    model = (model or "").strip() if isinstance(model, str) else ""

    if not prompt and not image_data_url and not images_data_urls:
        return JsonResponse({"error": "prompt is required (or include an image)"}, status=400)
    if not model:
        return JsonResponse({"error": "model is required"}, status=400)

    if (image_data_url or images_data_urls) and not _is_vision_model(model):
        return JsonResponse({"error": "Model is not vision-capable"}, status=400)

    rag = _extract_rag_spec(body)
    web = _extract_web_spec(body)

    stream = StreamRequest.objects.create(
        kind=StreamRequest.Kind.CHAT,
        payload={
            "prompt": prompt,
            "history": history,
            "model": model,
            "image": image_data_url,
            "images": images_data_urls,
            "rag": rag,
            "web": web,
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
    preflight_error = payload.get("__preflightError") if isinstance(payload.get("__preflightError"), dict) else None
    history = payload.get("history")
    image_data_url = payload.get("image")
    images_data_urls = payload.get("images")
    rag = payload.get("rag")
    web = payload.get("web")

    def gen():
        started_at_ms = time.perf_counter() * 1000.0
        yield _sse("start", {"model": model})

        prompt_with_context = _build_contextual_prompt(prompt, history)

        web_ctx = _maybe_build_web_context(
            {"web": web} if isinstance(web, dict) else {"web": bool(web)},
            fallback_query=prompt,
        )
        if web_ctx:
            prompt_with_context = _attach_web_context(prompt_with_context, web_ctx)

        rag_ctx = _maybe_build_rag_context({"rag": rag} if isinstance(rag, dict) else {})
        if rag_ctx:
            prompt_with_context = _attach_rag_context(prompt_with_context, rag_ctx)

        images_b64: list[str] = []
        if isinstance(images_data_urls, list) and images_data_urls:
            for data_url in images_data_urls:
                b64 = _parse_image_data_url(data_url)
                if b64:
                    images_b64.append(b64)
        elif image_data_url:
            b64 = _parse_image_data_url(image_data_url)
            if b64:
                images_b64 = [b64]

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

            for obj in _ollama_stream(
                model=model,
                prompt=prompt_with_context,
                options=None,
                images_b64=images_b64,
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

    vision_summary = body.get("visionSummary")
    vision_summary = vision_summary.strip() if isinstance(vision_summary, str) and vision_summary.strip() else None

    auto_image = body.get("autoImage")
    if auto_image is not None and not isinstance(auto_image, dict):
        return JsonResponse({"error": "autoImage must be an object"}, status=400)

    history = body.get("history")
    models = body.get("models")
    if isinstance(models, str):
        models = [models]
    if models is None:
        models = []
    if not isinstance(models, list):
        return JsonResponse({"error": "models must be a list (or string)"}, status=400)
    models = [m.strip() for m in models if isinstance(m, str) and m.strip()]

    image_path = body.get("imagePath") or body.get("image_path")
    image_path = image_path.strip() if isinstance(image_path, str) and image_path.strip() else None
    if image_path and not _resolve_vision_temp_image_path(image_path):
        return JsonResponse({"error": "Invalid imagePath"}, status=400)

    if not prompt and not image_data_url and not image_path:
        return JsonResponse({"error": "prompt is required (or include an image)"}, status=400)
    if not models:
        return JsonResponse({"error": "models is required"}, status=400)

    warning: str | None = None
    if image_data_url or image_path:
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

    rag = _extract_rag_spec(body)
    web = _extract_web_spec(body)

    fast_final = bool(body.get("fastFinal"))

    # DB-backed chat session/message (best-effort).
    session_id_in = _parse_uuid_str(body.get("sessionId"))
    session_obj: ChatSession | None = None
    if session_id_in:
        try:
            session_obj = ChatSession.objects.get(id=session_id_in)
        except Exception:
            session_obj = None
    if session_obj is None:
        title = body.get("sessionTitle")
        title = title.strip() if isinstance(title, str) and title.strip() else "Council session"
        try:
            session_obj = ChatSession.objects.create(title=title)
        except Exception:
            session_obj = None

    user_db_message: ChatMessage | None = None
    if session_obj is not None:
        try:
            user_db_message = ChatMessage.objects.create(
                session=session_obj,
                role=ChatMessage.Role.USER,
                model_id="",
                model_tag="",
                text=prompt,
                metrics={
                    "councilType": "general",
                    **({"hasImage": True} if (image_data_url or image_path) else {}),
                    **({"visionSummary": vision_summary} if isinstance(vision_summary, str) and vision_summary else {}),
                },
            )
        except Exception:
            user_db_message = None

    stream = StreamRequest.objects.create(
        kind=StreamRequest.Kind.COUNCIL,
        payload={
            "prompt": prompt,
            "history": history,
            "models": models,
            "image": image_data_url,
            "imagePath": image_path,
            "visionSummary": vision_summary,
            "autoImage": auto_image,
            "councilRunId": str(council_run.id),
            "rag": rag,
            "web": web,
            "fastFinal": fast_final,
            **(
                {
                    "chatSessionId": str(session_obj.id),
                    "chatUserMessageId": str(user_db_message.id) if user_db_message is not None else "",
                }
                if session_obj is not None
                else {}
            ),
        },
    )

    out = {
        "id": str(stream.id),
        "councilRunId": str(council_run.id),
        **(
            {
                "session": {
                    "id": str(session_obj.id),
                    "title": session_obj.title,
                    "createdAtIso": _dt_iso(session_obj.created_at),
                },
                "userMessage": {
                    "id": str(user_db_message.id) if user_db_message is not None else "",
                    "createdAtIso": _dt_iso(user_db_message.created_at) if user_db_message is not None else "",
                },
            }
            if session_obj is not None
            else {}
        ),
    }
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
    image_path = payload.get("imagePath") or payload.get("image_path")
    vision_summary = payload.get("visionSummary")
    vision_summary = vision_summary.strip() if isinstance(vision_summary, str) and vision_summary.strip() else None
    auto_image = payload.get("autoImage") if isinstance(payload.get("autoImage"), dict) else None
    council_run_id = payload.get("councilRunId")
    chat_session_id = _parse_uuid_str(payload.get("chatSessionId"))
    rag = payload.get("rag")
    web = payload.get("web")
    fast_final = bool(payload.get("fastFinal"))

    def _maybe_create_auto_image_stream(final_text: str) -> dict | None:
        """Create an image StreamRequest after the council final is complete.

        The image generation SSE remains a separate stream; we coordinate by returning
        the image stream id on the council "final" end event.
        """

        if not auto_image:
            return None
        if not bool(auto_image.get("enabled")):
            return None

        model = auto_image.get("model")
        model = model.strip() if isinstance(model, str) else ""
        if not model:
            model = "stable-diffusion:latest"

        preset = _normalize_image_preset(auto_image.get("preset") or ("quality" if auto_image.get("quality") else None))
        preset_defaults = _image_preset_defaults(preset, model)

        # Fast, deterministic fallback prompt (compression happens later in the image stream).
        prompt_img = _build_sd_prompt_from_vision_and_final(vision_summary, final_text).strip()
        if not prompt_img:
            return None

        stream = StreamRequest.objects.create(
            kind=StreamRequest.Kind.IMAGE,
            payload={
                "model": model,
                "prompt": prompt_img,
                "promptContext": {
                    "visionSummary": vision_summary,
                    "finalAnswer": final_text,
                },
                "preset": preset,
                "numImages": 1,
                "steps": int(preset_defaults.get("steps")) if isinstance(preset_defaults.get("steps"), int) else None,
                "width": int(preset_defaults.get("width")) if isinstance(preset_defaults.get("width"), int) else None,
                "height": int(preset_defaults.get("height")) if isinstance(preset_defaults.get("height"), int) else None,
                "cfgScale": float(preset_defaults.get("cfgScale"))
                if isinstance(preset_defaults.get("cfgScale"), (int, float))
                else None,
                "samplerName": preset_defaults.get("samplerName")
                if isinstance(preset_defaults.get("samplerName"), str)
                else None,
                "timeoutMs": int(preset_defaults.get("timeoutMs"))
                if isinstance(preset_defaults.get("timeoutMs"), int)
                else 600_000,
            },
        )

        return {"imageStreamId": str(stream.id), "imageModel": model}

    if not isinstance(models, list) or not models:
        return JsonResponse({"error": "invalid stream payload"}, status=400)

    # Apply prompt augmentation once at start (web + rag).
    prompt_for_deliberation = prompt
    web_ctx = _maybe_build_web_context(
        {"web": web} if isinstance(web, dict) else {"web": bool(web)},
        fallback_query=prompt,
    )
    if web_ctx:
        prompt_for_deliberation = _attach_web_context(prompt_for_deliberation, web_ctx)

    rag_ctx = _maybe_build_rag_context({"rag": rag} if isinstance(rag, dict) else {})
    if rag_ctx:
        prompt_for_deliberation = _attach_rag_context(prompt_for_deliberation, rag_ctx)
    prompt_with_context = _build_contextual_prompt(prompt_for_deliberation, history)
    images_b64: list[str] = []
    if image_data_url:
        b64 = _parse_image_data_url(image_data_url)
        if b64:
            images_b64 = [b64]
    elif image_path:
        p = _resolve_vision_temp_image_path(image_path)
        if p:
            try:
                images_b64 = [encode_image_to_base64(p)]
            except Exception:
                images_b64 = []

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
                options={"num_predict": NUM_PREDICT_ANSWER},
                images_b64=images_for_model,
                timeout_s=120 if fast_final else 600,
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
        chat_session: ChatSession | None = None
        if chat_session_id:
            try:
                chat_session = ChatSession.objects.get(id=chat_session_id)
            except Exception:
                chat_session = None

        saved_answer_models: set[str] = set()
        threads = [Thread(target=producer, args=(m,), daemon=True) for m in models]
        for t in threads:
            t.start()

        ended = 0
        while ended < len(models):
            event, data = q.get()

            # Persist each model answer when it completes, so DB timestamps reflect completion ordering.
            if (
                event == "end"
                and data.get("stage") == "answer"
                and chat_session is not None
                and isinstance(data.get("model"), str)
            ):
                model_tag = data.get("model")
                if model_tag and model_tag not in saved_answer_models:
                    saved_answer_models.add(model_tag)
                    ans = answers_by_model.get(model_tag) if isinstance(answers_by_model, dict) else None
                    txt = (ans or {}).get("text") if isinstance(ans, dict) else ""
                    if not isinstance(txt, str):
                        txt = ""
                    try:
                        db_msg = ChatMessage.objects.create(
                            session=chat_session,
                            role=ChatMessage.Role.MODEL,
                            model_id=model_tag,
                            model_tag=model_tag,
                            text=txt,
                            metrics={
                                "councilType": "general",
                                **({"streamMetrics": data.get("metrics")} if isinstance(data.get("metrics"), dict) else {}),
                            },
                        )
                        data["dbMessageId"] = str(db_msg.id)
                        data["createdAtIso"] = _dt_iso(db_msg.created_at)
                    except Exception:
                        pass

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
            # Persist final to DB (best-effort)
            final_db_id = ""
            final_created_iso = ""
            if chat_session is not None:
                try:
                    db_final = ChatMessage.objects.create(
                        session=chat_session,
                        role=ChatMessage.Role.MODEL,
                        model_id="council_final",
                        model_tag="",
                        text="No model responses available.",
                        metrics={"councilType": "general"},
                    )
                    final_db_id = str(db_final.id)
                    final_created_iso = _dt_iso(db_final.created_at)
                except Exception:
                    pass

            yield _sse(
                "end",
                {
                    "model": "council_final",
                    "stage": "final",
                    "ok": False,
                    "error": "No model responses available",
                    **({"dbMessageId": final_db_id} if final_db_id else {}),
                    **({"createdAtIso": final_created_iso} if final_created_iso else {}),
                },
            )
        elif len(ok_answers) < 2:
            best = ok_answers[0]
            best_model = best.get("model")
            final = {
                "ok": True,
                "model": best_model,
                "text": best.get("text") or "",
                "reason": "Only one model response available",
            }
            yield _sse("start", {"model": "council_final", "stage": "final", "bestModel": best_model})
            yield _sse("token", {"model": "council_final", "stage": "final", "token": final.get("text") or ""})
            auto = _maybe_create_auto_image_stream(final.get("text") or "")

            final_db_id = ""
            final_created_iso = ""
            if chat_session is not None:
                try:
                    db_final = ChatMessage.objects.create(
                        session=chat_session,
                        role=ChatMessage.Role.MODEL,
                        model_id="council_final",
                        model_tag="",
                        text=final.get("text") or "",
                        metrics={"councilType": "general", "reason": final.get("reason")},
                    )
                    final_db_id = str(db_final.id)
                    final_created_iso = _dt_iso(db_final.created_at)
                except Exception:
                    pass

            yield _sse(
                "end",
                {
                    "model": "council_final",
                    "stage": "final",
                    "ok": True,
                    **(auto or {}),
                    **({"dbMessageId": final_db_id} if final_db_id else {}),
                    **({"createdAtIso": final_created_iso} if final_created_iso else {}),
                },
            )
        else:
            if fast_final:
                # Fast path: pick the longest OK answer (usually more detailed) and return it
                # without critiques/voting to keep latency low for downstream tasks.
                best = max(ok_answers, key=lambda a: len((a.get("text") or "")))
                best_model = best.get("model")
                final = {
                    "ok": True,
                    "model": best_model,
                    "text": best.get("text") or "",
                    "reason": "fastFinal enabled; skipping critiques",
                }
                yield _sse("start", {"model": "council_final", "stage": "final", "bestModel": best_model})
                yield _sse("token", {"model": "council_final", "stage": "final", "token": final.get("text") or ""})
                auto = _maybe_create_auto_image_stream(final.get("text") or "")

                final_db_id = ""
                final_created_iso = ""
                if chat_session is not None:
                    try:
                        db_final = ChatMessage.objects.create(
                            session=chat_session,
                            role=ChatMessage.Role.MODEL,
                            model_id="council_final",
                            model_tag="",
                            text=final.get("text") or "",
                            metrics={"councilType": "general", "bestModel": best_model, "reason": final.get("reason")},
                        )
                        final_db_id = str(db_final.id)
                        final_created_iso = _dt_iso(db_final.created_at)
                    except Exception:
                        pass

                yield _sse(
                    "end",
                    {
                        "model": "council_final",
                        "stage": "final",
                        "ok": True,
                        **(auto or {}),
                        **({"dbMessageId": final_db_id} if final_db_id else {}),
                        **({"createdAtIso": final_created_iso} if final_created_iso else {}),
                    },
                )
            else:
                # Critiques
                critiques_by_reviewer: dict[str, dict] = {}

                def _critique_task(reviewer: str) -> dict:
                    critique_prompt = _build_critique_prompt(reviewer, prompt_for_deliberation, ok_answers, history)
                    out = _ollama_generate_safe(reviewer, critique_prompt, {"num_predict": NUM_PREDICT_CRITIQUE})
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
                final_prompt = _build_final_prompt(prompt_for_deliberation, best_model, ok_answers, ok_critiques, history)
                yield _sse("start", {"model": "council_final", "stage": "final", "bestModel": best_model})

                full_final = ""
                last_done_obj: dict | None = None
                try:
                    for obj in _ollama_stream(best_model, final_prompt, options={"num_predict": NUM_PREDICT_FINAL}):
                        if obj.get("done") is True:
                            last_done_obj = obj
                            break
                        chunk = obj.get("response") or ""
                        if not isinstance(chunk, str) or not chunk:
                            continue
                        full_final += chunk
                        yield _sse("token", {"model": "council_final", "stage": "final", "token": chunk})

                    # Guardrail: if the final model echoes the prompt/history, fall back to the selected best answer.
                    lowered = (full_final or "").lower().strip()
                    if (
                        "conversation_so_far" in lowered
                        or "user_prompt" in lowered
                        or lowered.startswith("user:")
                        or lowered.startswith("council:")
                    ):
                        best_answer = next((a for a in ok_answers if a.get("model") == best_model), ok_answers[0])
                        full_final = (best_answer.get("text") or "").strip()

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
                    auto = _maybe_create_auto_image_stream(final.get("text") or "")

                    final_db_id = ""
                    final_created_iso = ""
                    if chat_session is not None:
                        try:
                            db_final = ChatMessage.objects.create(
                                session=chat_session,
                                role=ChatMessage.Role.MODEL,
                                model_id="council_final",
                                model_tag="",
                                text=final.get("text") or "",
                                metrics={"councilType": "general", "bestModel": best_model, "votes": votes, "finalMetrics": final.get("metrics")},
                            )
                            final_db_id = str(db_final.id)
                            final_created_iso = _dt_iso(db_final.created_at)
                        except Exception:
                            pass

                    yield _sse(
                        "end",
                        {
                            "model": "council_final",
                            "stage": "final",
                            "ok": True,
                            **(auto or {}),
                            **({"dbMessageId": final_db_id} if final_db_id else {}),
                            **({"createdAtIso": final_created_iso} if final_created_iso else {}),
                        },
                    )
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
                    auto = _maybe_create_auto_image_stream(final.get("text") or "")

                    final_db_id = ""
                    final_created_iso = ""
                    if chat_session is not None:
                        try:
                            db_final = ChatMessage.objects.create(
                                session=chat_session,
                                role=ChatMessage.Role.MODEL,
                                model_id="council_final",
                                model_tag="",
                                text=final.get("text") or "",
                                metrics={"councilType": "general", "bestModel": best_model, "votes": votes, "reason": final.get("reason")},
                            )
                            final_db_id = str(db_final.id)
                            final_created_iso = _dt_iso(db_final.created_at)
                        except Exception:
                            pass

                    yield _sse(
                        "end",
                        {
                            "model": "council_final",
                            "stage": "final",
                            "ok": True,
                            **(auto or {}),
                            **({"dbMessageId": final_db_id} if final_db_id else {}),
                            **({"createdAtIso": final_created_iso} if final_created_iso else {}),
                        },
                    )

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


def math_council_models(request):
    """GET /api/math-council/models/ -> configured Math Council models."""
    if request.method != "GET":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    configured = load_math_council_models()
    try:
        installed = _ollama_installed_model_tags(timeout_s=1.5)
    except Exception:
        installed = set()

    usable = [m for m in configured if not installed or m.tag in installed]
    missing = [m.tag for m in configured if installed and m.tag not in installed]

    final_model = load_math_council_final_model_tag(usable or configured)
    return JsonResponse(
        {
            "models": [{"id": m.id, "name": m.name, "tag": m.tag} for m in usable],
            "finalModel": final_model,
            "missingModels": missing,
            "hint": "Install missing models with: ollama pull <model>" if missing else "",
        }
    )


@csrf_exempt
def math_council_stream_start(request):
    """POST /api/math-council/stream/start/ -> returns a stream id for SSE."""
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    try:
        body = json.loads((request.body or b"{}").decode("utf-8"))
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    prompt, _image_data_url = _extract_text_and_image_from_body(body)
    history = body.get("history")

    if not prompt:
        return JsonResponse({"error": "prompt is required"}, status=400)

    configured = load_math_council_models()
    configured_tags = [m.tag for m in configured]
    allowed = set(configured_tags)

    requested_models = body.get("models")
    if isinstance(requested_models, str):
        requested_models = [requested_models]
    if requested_models is None:
        requested_models = []
    if not isinstance(requested_models, list):
        return JsonResponse({"error": "models must be a list (or string)"}, status=400)
    requested_tags = [m.strip() for m in requested_models if isinstance(m, str) and m.strip()]

    # Default: use all configured math models.
    chosen_tags = configured_tags
    if requested_tags:
        invalid = [t for t in requested_tags if t not in allowed]
        if invalid:
            return JsonResponse(
                {
                    "error": "Unknown math council model tag",
                    "invalid": invalid,
                    "allowed": configured_tags,
                },
                status=400,
            )
        chosen_tags = requested_tags

    # Filter to installed models (avoid streaming a bunch of 404s).
    try:
        installed = _ollama_installed_model_tags(timeout_s=1.5)
    except Exception:
        installed = set()

    if installed:
        missing = [t for t in chosen_tags if t not in installed]
        chosen_tags = [t for t in chosen_tags if t in installed]
        if not chosen_tags:
            return JsonResponse(
                {
                    "error": "No Math Council models are installed in Ollama",
                    "missingModels": missing,
                    "hint": "Install at least one model with: ollama pull <model>",
                },
                status=400,
            )

    rag = _extract_rag_spec(body)
    web = _extract_web_spec(body)
    fast_final = bool(body.get("fastFinal"))

    # DB-backed chat session/message (best-effort).
    session_id_in = _parse_uuid_str(body.get("sessionId"))
    session_obj: ChatSession | None = None
    if session_id_in:
        try:
            session_obj = ChatSession.objects.get(id=session_id_in)
        except Exception:
            session_obj = None
    if session_obj is None:
        title = body.get("sessionTitle")
        title = title.strip() if isinstance(title, str) and title.strip() else "Math council session"
        try:
            session_obj = ChatSession.objects.create(title=title)
        except Exception:
            session_obj = None

    user_db_message: ChatMessage | None = None
    if session_obj is not None:
        try:
            user_db_message = ChatMessage.objects.create(
                session=session_obj,
                role=ChatMessage.Role.USER,
                model_id="",
                model_tag="",
                text=prompt,
                metrics={"councilType": "math"},
            )
        except Exception:
            user_db_message = None

    stream = StreamRequest.objects.create(
        kind=StreamRequest.Kind.MATH_COUNCIL,
        payload={
            "prompt": prompt,
            "history": history,
            "models": chosen_tags,
            "rag": rag,
            "web": web,
            "fastFinal": fast_final,
            "deepReasoning": bool(body.get("deepReasoning")),
            **(
                {
                    "chatSessionId": str(session_obj.id),
                    "chatUserMessageId": str(user_db_message.id) if user_db_message is not None else "",
                }
                if session_obj is not None
                else {}
            ),
        },
    )

    out = {
        "id": str(stream.id),
        "models": [
            {"id": m.id, "name": m.name, "tag": m.tag}
            for m in configured
            if m.tag in set(chosen_tags)
        ],
        "finalModel": load_math_council_final_model_tag([m for m in configured if m.tag in set(chosen_tags)] or configured),
        **(
            {
                "session": {
                    "id": str(session_obj.id),
                    "title": session_obj.title,
                    "createdAtIso": _dt_iso(session_obj.created_at),
                },
                "userMessage": {
                    "id": str(user_db_message.id) if user_db_message is not None else "",
                    "createdAtIso": _dt_iso(user_db_message.created_at) if user_db_message is not None else "",
                },
            }
            if session_obj is not None
            else {}
        ),
    }
    return JsonResponse(out)


def math_council_stream(request):
    """GET /api/math-council/stream/?id=... -> SSE token stream across Math Council models."""
    stream_id = request.GET.get("id")
    if not stream_id:
        return JsonResponse({"error": "id is required"}, status=400)

    try:
        sr = StreamRequest.objects.get(id=stream_id, kind=StreamRequest.Kind.MATH_COUNCIL)
    except Exception:
        return JsonResponse({"error": "stream not found"}, status=404)

    payload = sr.payload if isinstance(sr.payload, dict) else {}
    prompt = (payload.get("prompt") or "").strip()
    history = payload.get("history")
    models = payload.get("models")
    rag = payload.get("rag")
    web = payload.get("web")
    fast_final = bool(payload.get("fastFinal"))
    deep_reasoning_enabled = bool(payload.get("deepReasoning"))
    chat_session_id = _parse_uuid_str(payload.get("chatSessionId"))

    if not prompt:
        return JsonResponse({"error": "invalid stream payload"}, status=400)
    if not isinstance(models, list) or not models:
        return JsonResponse({"error": "invalid stream payload"}, status=400)

    configured = load_math_council_models()
    final_model = load_math_council_final_model_tag(configured)

    # Apply prompt augmentation once at start (web + rag), then attach history.
    prompt_for_deliberation = prompt
    web_ctx = _maybe_build_web_context(
        {"web": web} if isinstance(web, dict) else {"web": bool(web)},
        fallback_query=prompt,
    )
    if web_ctx:
        prompt_for_deliberation = _attach_web_context(prompt_for_deliberation, web_ctx)

    rag_ctx = _maybe_build_rag_context({"rag": rag} if isinstance(rag, dict) else {})
    if rag_ctx:
        prompt_for_deliberation = _attach_rag_context(prompt_for_deliberation, rag_ctx)

    prompt_with_context = _build_contextual_prompt(prompt_for_deliberation, history)
    prompt_with_context = f"{MATH_COUNCIL_SYSTEM_PROMPT}\n\n{prompt_with_context}".strip()

    q: Queue[tuple[str, dict]] = Queue()
    answers_by_model: dict[str, dict] = {}

    def producer(model: str) -> None:
        started_at_ms = time.perf_counter() * 1000.0
        q.put(("start", {"model": model, "stage": "answer"}))
        full_text = ""
        first_token_at_ms: float | None = None
        last_done_obj: dict | None = None

        try:
            for obj in _ollama_stream(
                model=model,
                prompt=prompt_with_context,
                options={"num_predict": NUM_PREDICT_ANSWER},
                timeout_s=120 if fast_final else 600,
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
            err_msg = _ollama_http_error_user_message(model, exc, body_txt)
            answers_by_model[model] = {
                "model": model,
                "ok": False,
                "error": err_msg,
                "details": body_txt.strip()[:2000],
                "metrics": {"startedAtMs": started_at_ms, "completedAtMs": time.perf_counter() * 1000.0},
            }
            q.put(("end", {"model": model, "stage": "answer", "ok": False, "error": err_msg}))
        except Exception as exc:
            answers_by_model[model] = {
                "model": model,
                "ok": False,
                "error": "Stream failed",
                "details": str(exc),
                "metrics": {"startedAtMs": started_at_ms, "completedAtMs": time.perf_counter() * 1000.0},
            }
            q.put(("end", {"model": model, "stage": "answer", "ok": False, "error": "Stream failed"}))

    def _build_math_final_prompt(question: str, answers: list[dict]) -> str:
        parts: list[str] = [
            MATH_COUNCIL_SYSTEM_PROMPT.strip(),
            "TASK: Synthesize a single best answer to the user question using the candidate solutions.",
            "You must produce a correct, concise solution. If solutions disagree, resolve the disagreement.",
            "Return the final answer only (no meta commentary about the models).",
            "",
            "USER QUESTION:",
            question.strip(),
            "",
            "CANDIDATE ANSWERS:",
        ]
        for a in answers:
            model = (a.get("model") or "").strip() if isinstance(a, dict) else ""
            text = (a.get("text") or "").strip() if isinstance(a, dict) else ""
            if not text:
                continue
            parts.append(f"--- {model} ---")
            parts.append(text)
            parts.append("")
        return "\n".join(parts).strip()

    def gen():
        chat_session: ChatSession | None = None
        if chat_session_id:
            try:
                chat_session = ChatSession.objects.get(id=chat_session_id)
            except Exception:
                chat_session = None

        saved_answer_models: set[str] = set()
        threads = [Thread(target=producer, args=(m,), daemon=True) for m in models]
        for t in threads:
            t.start()

        ended = 0
        while ended < len(models):
            event, data = q.get()

            if (
                event == "end"
                and data.get("stage") == "answer"
                and chat_session is not None
                and isinstance(data.get("model"), str)
            ):
                model_tag = data.get("model")
                if model_tag and model_tag not in saved_answer_models:
                    saved_answer_models.add(model_tag)
                    ans = answers_by_model.get(model_tag) if isinstance(answers_by_model, dict) else None
                    txt = (ans or {}).get("text") if isinstance(ans, dict) else ""
                    if not isinstance(txt, str):
                        txt = ""
                    try:
                        db_msg = ChatMessage.objects.create(
                            session=chat_session,
                            role=ChatMessage.Role.MODEL,
                            model_id=model_tag,
                            model_tag=model_tag,
                            text=txt,
                            metrics={
                                "councilType": "math",
                                **({"streamMetrics": data.get("metrics")} if isinstance(data.get("metrics"), dict) else {}),
                            },
                        )
                        data["dbMessageId"] = str(db_msg.id)
                        data["createdAtIso"] = _dt_iso(db_msg.created_at)
                    except Exception:
                        pass

            yield _sse(event, data)
            if event == "end" and data.get("stage") == "answer":
                ended += 1

        for t in threads:
            t.join(timeout=0.2)

        answers = [answers_by_model.get(m, {"model": m, "ok": False, "error": "missing"}) for m in models]
        ok_answers = [a for a in answers if a.get("ok") is True]

        # Final consolidation
        final_synth_label = "math_council_final"

        # If deep reasoning requested, try Devstral sequentially (guarded by memory checks and env override)
        if deep_reasoning_enabled:
            devstral_tag = None
            for m in configured:
                if _is_devstral_model(m.tag):
                    devstral_tag = m.tag
                    break
            if not devstral_tag:
                devstral_tag = os.getenv("PAKNA_MATH_COUNCIL_DEVSTRAL", "").strip() or None

            if devstral_tag:
                # Check memory availability
                if _is_memory_low_for_devstral():
                    logger.info("Deep reasoning requested but memory low; disabling Devstral and falling back")
                    yield _sse("warning", {"kind": "memory_low", "message": "Devstral disabled: low memory, falling back to lightweight synthesizer"})
                else:
                    # Attempt Devstral sequential final synthesis
                    final_synth_model = devstral_tag
                    yield _sse("start", {"model": final_synth_label, "stage": "final", "synthModel": final_synth_model})

                    final_prompt_dev = _build_math_final_prompt(prompt_for_deliberation, ok_answers, use_devstral=True)
                    full_final = ""
                    last_done_obj: dict | None = None
                    start_time = time.perf_counter()

                    dev_num_predict = _env_int("PAKNA_DEVSTRAL_NUM_PREDICT", min(NUM_PREDICT_FINAL, 1024))
                    dev_timeout = _env_int("PAKNA_DEVSTRAL_TIMEOUT_SECONDS", 180, min_value=10, max_value=3600)

                    final_q: Queue[tuple[str, object]] = Queue()

                    def dev_producer() -> None:
                        try:
                            for obj in _ollama_stream(final_synth_model, final_prompt_dev, options={"num_predict": dev_num_predict, "num_ctx": 4096}, timeout_s=dev_timeout):
                                final_q.put(("obj", obj))
                            final_q.put(("done", None))
                        except urllib.error.HTTPError as exc:
                            try:
                                body_txt = exc.read().decode("utf-8", errors="replace")
                            except Exception:
                                body_txt = ""
                            logger.exception("Devstral producer HTTPError model=%s code=%s", final_synth_model, getattr(exc, 'code', None))
                            final_q.put(("error", {"type": "http", "code": getattr(exc, 'code', None), "body": body_txt}))
                        except Exception as exc:
                            logger.exception("Devstral producer failed for model=%s", final_synth_model)
                            final_q.put(("error", {"type": "exception", "details": str(exc)}))

                    t_dev = Thread(target=dev_producer, daemon=True)
                    t_dev.start()

                    idle_start = time.perf_counter()
                    while True:
                        try:
                            typ, payload = final_q.get(timeout=8)
                        except Empty:
                            yield _sse("token", {"model": "math_council_keepalive", "stage": "ping", "token": "PING"})
                            if time.perf_counter() - idle_start > dev_timeout:
                                logger.exception("Devstral final synthesis timed out")
                                yield _sse("synth_error", {"model": final_synth_label, "stage": "final", "message": "Devstral timed out; falling back to fast synthesizer"})
                                final_synth_model = None
                                break
                            continue

                        idle_start = time.perf_counter()

                        if typ == "obj":
                            obj = payload
                            if obj.get("done") is True:
                                last_done_obj = obj
                                break
                            chunk = obj.get("response") or ""
                            if not isinstance(chunk, str) or not chunk:
                                continue
                            full_final += chunk
                            yield _sse("token", {"model": final_synth_label, "stage": "final", "token": chunk})
                        elif typ == "done":
                            break
                        elif typ == "error":
                            logger.exception("Devstral producer reported an error: %s", payload)
                            yield _sse("synth_error", {"model": final_synth_label, "stage": "final", "message": "Devstral failed; falling back to fast synthesizer"})
                            final_synth_model = None
                            break

                    t_dev.join(timeout=0.2)

                    # If Devstral succeeded (had done or tokens), finish here
                    if (last_done_obj or full_final) and final_synth_model == devstral_tag:
                        duration = time.perf_counter() - start_time
                        logger.info(
                            "Devstral final complete: model=%s duration_s=%.3f eval_count=%s",
                            final_synth_model,
                            duration,
                            (last_done_obj or {}).get("eval_count"),
                        )
                        yield _sse(
                            "end",
                            {
                                "model": final_synth_label,
                                "stage": "final",
                                "ok": True,
                                "metrics": {"evalCount": (last_done_obj or {}).get("eval_count")},
                            },
                        )
                        return
                    # Otherwise continue to fallback to fast synthesizer

        # Default final synthesizer (fast): use configured final_model (e.g., SmoLLM2)
        yield _sse("start", {"model": "math_council_final", "stage": "final", "synthModel": final_model})

        if len(ok_answers) < 1:
            yield _sse("token", {"model": "math_council_final", "stage": "final", "token": "No model responses available."})
            yield _sse("end", {"model": "math_council_final", "stage": "final", "ok": False, "error": "No model responses available"})
            return

        if fast_final:
            best = max(ok_answers, key=lambda a: len((a.get("text") or "")))
            best_text = (best.get("text") or "").strip()
            yield _sse("token", {"model": "math_council_final", "stage": "final", "token": best_text})
            yield _sse("end", {"model": "math_council_final", "stage": "final", "ok": True, "reason": "fastFinal enabled; returning longest answer"})
            return

        final_prompt = _build_math_final_prompt(prompt_for_deliberation, ok_answers)
        full_final = ""
        last_done_obj: dict | None = None
        try:
            for obj in _ollama_stream(final_model, final_prompt, options={"num_predict": NUM_PREDICT_FINAL}):
                if obj.get("done") is True:
                    last_done_obj = obj
                    break
                chunk = obj.get("response") or ""
                if not isinstance(chunk, str) or not chunk:
                    continue
                full_final += chunk
                yield _sse("token", {"model": "math_council_final", "stage": "final", "token": chunk})

            # Verification: Check if the final answer is mathematically valid
            verification_result = None
            try:
                verification_result = verify_answer(
                    question=prompt,
                    final_answer=full_final,
                )
                log_verification(prompt, full_final, verification_result, logger)
                yield _sse(
                    "verification",
                    verification_result.to_dict(),
                )
            except Exception as e:
                logger.warning(f"Verification failed: {str(e)}", exc_info=True)
                # Don't crash streaming; verification is informational

            yield _sse(
                "end",
                {
                    "model": "math_council_final",
                    "stage": "final",
                    "ok": True,
                    "metrics": {
                        "evalCount": (last_done_obj or {}).get("eval_count"),
                        "totalDurationNs": (last_done_obj or {}).get("total_duration"),
                        "promptEvalDurationNs": (last_done_obj or {}).get("prompt_eval_duration"),
                    },
                },
            )
        except Exception:
            best = max(ok_answers, key=lambda a: len((a.get("text") or "")))
            best_text = (best.get("text") or "").strip()
            if best_text:
                yield _sse("token", {"model": "math_council_final", "stage": "final", "token": best_text})
            yield _sse(
                "end",
                {
                    "model": "math_council_final",
                    "stage": "final",
                    "ok": True,
                    "reason": "Final synthesis failed; returning best initial answer",
                },
            )

    resp = StreamingHttpResponse(gen(), content_type="text/event-stream")
    resp["Cache-Control"] = "no-cache"
    resp["X-Accel-Buffering"] = "no"
    return resp


@csrf_exempt
def vision_upload(request):
    """POST /api/vision/upload/ -> upload and validate an image for vision inference.
    
    Body:
      multipart/form-data with 'image' file field
      
    Response:
      {
        "ok": true,
        "image_id": "...",
        "image_path": "...",
        "width": 1920,
        "height": 1080,
        "format": "image/jpeg",
        "size_kb": 150.0
      }
    """
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    # Be tolerant about the form field name. Frontends sometimes use `file`.
    uploaded_file = None
    if "image" in request.FILES:
        uploaded_file = request.FILES["image"]
    elif "file" in request.FILES:
        uploaded_file = request.FILES["file"]
    elif len(request.FILES) == 1:
        uploaded_file = next(iter(request.FILES.values()))

    if uploaded_file is None:
        return JsonResponse(
            {
                "ok": False,
                "error": "Missing image file field (expected multipart/form-data with field 'image')",
                "details": {
                    "content_type": request.META.get("CONTENT_TYPE", ""),
                    "files_keys": list(request.FILES.keys()),
                    "post_keys": list(request.POST.keys()),
                },
            },
            status=400,
        )
    
    try:
        # Read file bytes
        image_bytes = uploaded_file.read()

        # Normalize (e.g., HEIC -> JPEG) before validation.
        norm_bytes, norm_name, norm_ct = normalize_uploaded_image(
            image_bytes,
            getattr(uploaded_file, "name", "image"),
            getattr(uploaded_file, "content_type", None),
        )
        
        # Validate image
        mime_type, width, height = validate_image(norm_bytes, norm_name, norm_ct)
        
        # Save to temp directory
        temp_path = save_temp_image(norm_bytes, norm_name)
        
        # Generate image ID
        image_id = f"vision-{temp_path.stem}"
        
        log_vision_operation("UPLOAD", {
            "image_id": image_id,
            "filename": uploaded_file.name,
            "size_bytes": len(image_bytes),
            "dimensions": f"{width}x{height}",
            "format": mime_type,
        })
        
        return JsonResponse({
            "ok": True,
            "image_id": image_id,
            "image_path": str(temp_path),
            "width": width,
            "height": height,
            "format": mime_type,
            "size_kb": len(norm_bytes) / 1024.0,
        })
    
    except VisionValidationError as e:
        logger.warning(
            f"Vision image validation failed: {str(e)} (name={getattr(uploaded_file, 'name', '')}, "
            f"content_type={getattr(uploaded_file, 'content_type', '')}, size={getattr(uploaded_file, 'size', '')})"
        )
        if getattr(settings, "DEBUG", False):
            try:
                print(
                    "Vision upload validation failed:",
                    str(e),
                    "name=", getattr(uploaded_file, "name", ""),
                    "content_type=", getattr(uploaded_file, "content_type", ""),
                    "size=", getattr(uploaded_file, "size", ""),
                    "request_content_type=", request.META.get("CONTENT_TYPE", ""),
                    flush=True,
                )
            except Exception:
                pass
        return JsonResponse(
            {
                "ok": False,
                "error": str(e),
                "details": {
                    "filename": getattr(uploaded_file, "name", ""),
                    "content_type_hint": getattr(uploaded_file, "content_type", ""),
                    "size_bytes": getattr(uploaded_file, "size", None),
                    "request_content_type": request.META.get("CONTENT_TYPE", ""),
                },
            },
            status=400,
        )
    except Exception as e:
        logger.error(f"Vision upload failed: {str(e)}", exc_info=True)
        return JsonResponse(
            {"ok": False, "error": "Upload failed"},
            status=500,
        )


@csrf_exempt
def vision_reasoning_start(request):
    """POST /api/vision/reasoning/start/ -> start vision-based reasoning with uploaded image.
    
    Body:
      {
        "image_path": "...",
        "prompt": "...",
        "model": "llava:7b"  # optional, defaults to first available
      }
      
    Response:
      {
        "ok": true,
        "id": "stream-...",
        "model": "llava:7b"
      }
    """
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)
    
    try:
        payload = json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)
    
    image_path_str = payload.get("image_path", "").strip()
    prompt = payload.get("prompt", "").strip()
    model = payload.get("model", "llava:7b").strip()
    
    if not image_path_str or not prompt:
        return JsonResponse(
            {"error": "Missing 'image_path' or 'prompt'"},
            status=400,
        )
    
    if not Path(image_path_str).exists():
        return JsonResponse(
            {"error": "Image file not found"},
            status=404,
        )
    
    # Generate stream ID
    stream_id = f"vision-{uid('stream')}"
    
    # Store inference context
    vision_context[stream_id] = {
        "image_path": image_path_str,
        "prompt": prompt,
        "model": model,
    }
    
    log_vision_operation("REASONING_START", {
        "stream_id": stream_id,
        "model": model,
        "has_image": True,
    })
    
    return JsonResponse({
        "ok": True,
        "id": stream_id,
        "model": model,
    })


# Global dict for vision context (stream_id -> {image_path, prompt, model})
vision_context = {}


@csrf_exempt
def vision_stream(request):
    """GET /api/vision/stream/?id=... -> SSE stream for vision inference.
    
    Emits events:
      - start: inference starting
      - token: individual response tokens
      - vision_metadata: model, image dimensions, etc.
      - warning: fallback or non-fatal error
      - end: inference complete
    """
    if request.method != "GET":
        return JsonResponse({"error": "Method not allowed"}, status=405)
    
    stream_id = request.GET.get("id", "").strip()
    if not stream_id or stream_id not in vision_context:
        return JsonResponse({"error": "Invalid stream ID"}, status=404)
    
    ctx = vision_context.pop(stream_id, {})
    image_path = Path(ctx.get("image_path", ""))
    prompt = ctx.get("prompt", "")
    model = ctx.get("model", "llava:7b")
    
    def gen():
        """Generate SSE events for vision inference."""
        try:
            # Emit start
            yield _sse("start", {"model": model, "stage": "vision"})
            
            # Encode image to base64
            try:
                image_base64 = encode_image_to_base64(image_path)
            except Exception as e:
                logger.error(f"Failed to encode image: {str(e)}", exc_info=True)
                yield _sse("warning", {
                    "message": "Could not process image; using text-only reasoning",
                    "reason": "image_encode_failed",
                })
                # Fall back to text-only
                model_to_use = "neural-chat:7b"
                prompt_to_use = prompt
                image_base64 = None
            else:
                model_to_use = model
                prompt_to_use = build_vision_prompt("(Image provided to vision model)", prompt)
                
                # Emit vision metadata
                try:
                    width = 0
                    height = 0
                    mime = "image/jpeg"
                    if image_path.exists():
                        from PIL import Image
                        img = Image.open(image_path)
                        width, height = img.size
                        mime = f"image/{image_path.suffix[1:].lower()}"
                except Exception:
                    pass
                
                vision_metadata = VisionMetadata(
                    model=model,
                    image_count=1,
                    image_width=width,
                    image_height=height,
                    image_format=mime,
                )
                yield _sse("vision_metadata", vision_metadata.to_dict())
            
            # Stream tokens from vision model or fallback
            full_response = ""
            last_done_obj = None
            
            try:
                for obj in _ollama_stream(
                    model_to_use,
                    prompt_to_use,
                    images=[image_base64] if image_base64 else None,
                ):
                    if obj.get("done") is True:
                        last_done_obj = obj
                        break
                    chunk = obj.get("response") or ""
                    if not isinstance(chunk, str) or not chunk:
                        continue
                    full_response += chunk
                    yield _sse("token", {
                        "model": model_to_use,
                        "stage": "vision",
                        "token": chunk,
                    })
            except Exception as e:
                logger.error(f"Vision streaming error: {str(e)}", exc_info=True)
                yield _sse("warning", {
                    "message": "Vision inference error; reverting to text",
                    "reason": "stream_failed",
                })
            
            # Emit end
            yield _sse("end", {
                "model": model_to_use,
                "stage": "vision",
                "ok": True,
                "metrics": {
                    "evalCount": (last_done_obj or {}).get("eval_count"),
                    "totalDurationNs": (last_done_obj or {}).get("total_duration"),
                    "promptEvalDurationNs": (last_done_obj or {}).get("prompt_eval_duration"),
                },
            })
            
            log_vision_operation("REASONING_COMPLETE", {
                "stream_id": stream_id,
                "model": model_to_use,
                "tokens": len(full_response.split()),
            })
        
        except Exception as e:
            logger.error(f"Vision SSE generation failed: {str(e)}", exc_info=True)
            yield _sse("end", {
                "model": model,
                "stage": "vision",
                "ok": False,
                "error": "Vision inference failed",
            })
    
    resp = StreamingHttpResponse(gen(), content_type="text/event-stream")
    resp["Cache-Control"] = "no-cache"
    resp["X-Accel-Buffering"] = "no"
    return resp


def image_health(request):
    """GET /api/image/health/ -> basic health check for the configured image backend."""
    if request.method != "GET":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    hc = _a1111_health_check(timeout_s=2.5)
    return JsonResponse(
        {
            "status": "ok" if hc.get("ok") else "down",
            "backend": hc.get("backend") or IMAGE_GEN_BACKEND,
            "url": hc.get("url") or A1111_BASE_URL,
            **({"autostart": hc.get("autostart")} if isinstance(hc.get("autostart"), dict) else {}),
            **({"autostartError": hc.get("autostartError")} if isinstance(hc.get("autostartError"), str) else {}),
            **({"error": hc.get("error")} if hc.get("error") else {}),
            **({"details": hc.get("details")} if hc.get("details") else {}),
            **({"hint": hc.get("hint")} if hc.get("hint") else {}),
        }
    )


@csrf_exempt
def image_generate_start(request):
    """POST /api/image/generate/start/ -> returns a stream id for image generation SSE.

    Body:
      {
        "model": "flux",
        "prompt": "...",
        "negativePrompt": "optional",
        "seed": 123,
        "numImages": 1,
                "steps": 10,
                "width": 512,
                "height": 512,
                "cfgScale": 7.0,
                "samplerName": "Euler a",
        "timeoutMs": 240000
      }
    """
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    try:
        body = json.loads((request.body or b"{}").decode("utf-8"))
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    if not isinstance(body, dict):
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    model = body.get("model")
    prompt = body.get("prompt")
    negative_prompt = body.get("negativePrompt")
    init_image_data_url = body.get("initImageDataUrl")
    init_image_path = body.get("initImagePath") or body.get("init_image_path")
    denoising_strength = body.get("denoisingStrength")
    seed = body.get("seed")
    num_images = body.get("numImages")
    steps = body.get("steps")
    width = body.get("width")
    height = body.get("height")
    cfg_scale = body.get("cfgScale")
    sampler_name = body.get("samplerName")
    preset = body.get("preset")
    timeout_ms = body.get("timeoutMs")

    model = model.strip() if isinstance(model, str) else ""
    prompt = prompt.strip() if isinstance(prompt, str) else ""
    negative_prompt = negative_prompt.strip() if isinstance(negative_prompt, str) else None
    init_image_data_url = init_image_data_url.strip() if isinstance(init_image_data_url, str) and init_image_data_url.strip() else None
    init_image_path = init_image_path.strip() if isinstance(init_image_path, str) and init_image_path.strip() else None

    denoise_val: float | None = None
    if isinstance(denoising_strength, (int, float)):
        denoise_val = float(denoising_strength)
    elif isinstance(denoising_strength, str):
        try:
            denoise_val = float(denoising_strength.strip())
        except Exception:
            denoise_val = None
    if denoise_val is not None:
        denoise_val = max(0.05, min(0.95, denoise_val))
    seed_val: int | None = None
    if isinstance(seed, int):
        seed_val = seed
    elif isinstance(seed, str) and seed.strip().isdigit():
        seed_val = int(seed.strip())

    n = 1
    if isinstance(num_images, int):
        n = num_images
    elif isinstance(num_images, str) and num_images.strip().isdigit():
        n = int(num_images.strip())
    n = max(1, min(4, n))

    steps_val: int | None = None
    if isinstance(steps, int):
        steps_val = steps
    elif isinstance(steps, str) and steps.strip().isdigit():
        steps_val = int(steps.strip())
    if steps_val is not None:
        steps_val = max(1, min(100, steps_val))

    width_val: int | None = None
    if isinstance(width, int):
        width_val = width
    elif isinstance(width, str) and width.strip().isdigit():
        width_val = int(width.strip())
    if width_val is not None:
        width_val = max(64, min(2048, width_val))

    height_val: int | None = None
    if isinstance(height, int):
        height_val = height
    elif isinstance(height, str) and height.strip().isdigit():
        height_val = int(height.strip())
    if height_val is not None:
        height_val = max(64, min(2048, height_val))

    cfg_scale_val: float | None = None
    if isinstance(cfg_scale, (int, float)):
        cfg_scale_val = float(cfg_scale)
    elif isinstance(cfg_scale, str):
        try:
            cfg_scale_val = float(cfg_scale.strip())
        except Exception:
            cfg_scale_val = None
    if cfg_scale_val is not None:
        cfg_scale_val = max(1.0, min(30.0, cfg_scale_val))

    sampler_name_val = sampler_name.strip() if isinstance(sampler_name, str) and sampler_name.strip() else None

    preset_val: str | None = None
    if isinstance(preset, str) and preset.strip():
        preset_val = _normalize_image_preset(preset)

    # If a preset is specified, use it to fill in missing tuning values.
    if preset_val:
        preset_defaults = _image_preset_defaults(preset_val, model)
        if steps_val is None and isinstance(preset_defaults.get("steps"), int):
            steps_val = preset_defaults["steps"]
        if width_val is None and isinstance(preset_defaults.get("width"), int):
            width_val = preset_defaults["width"]
        if height_val is None and isinstance(preset_defaults.get("height"), int):
            height_val = preset_defaults["height"]
        if cfg_scale_val is None and isinstance(preset_defaults.get("cfgScale"), (int, float)):
            cfg_scale_val = float(preset_defaults["cfgScale"])
        if sampler_name_val is None and isinstance(preset_defaults.get("samplerName"), str):
            sampler_name_val = preset_defaults["samplerName"]

    t_ms = 240_000
    if isinstance(timeout_ms, int):
        t_ms = timeout_ms
    elif isinstance(timeout_ms, str) and timeout_ms.strip().isdigit():
        t_ms = int(timeout_ms.strip())
    t_ms = max(10_000, min(600_000, t_ms))

    if not prompt:
        return JsonResponse({"error": "prompt is required"}, status=400)
    if not model:
        return JsonResponse({"error": "model is required"}, status=400)

    low_model = (model or "").strip().lower()
    if (init_image_data_url or init_image_path) and not (_image_model_uses_a1111(model) or _is_image_council_model(low_model)):
        return JsonResponse(
            {"error": "Init image is only supported for stable-diffusion:* models"},
            status=400,
        )

    if init_image_path:
        if not _resolve_vision_temp_image_path(init_image_path):
            return JsonResponse({"error": "Invalid initImagePath"}, status=400)

    # Preflight: only hard-check A1111 when the requested model actually uses it.
    # For remote/OpenAI-style backends, we validate config and let runtime errors surface via SSE.
    preflight_error: dict | None = None
    low_model = (model or "").strip().lower()
    if low_model in {"z-image-turbo", "ovis-image-7b"}:
        base = Z_IMAGE_TURBO_BASE_URL if low_model == "z-image-turbo" else OVIS_IMAGE_7B_BASE_URL
        if not base:
            preflight_error = {
                "error": "Image backend URL not configured",
                "details": "Missing environment variable for this model",
                "hint": "Set PAKNA_Z_IMAGE_TURBO_URL or PAKNA_OVIS_IMAGE_7B_URL (OpenAI Images API compatible)",
            }
    elif _is_image_council_model(low_model):
        # Council can proceed if at least one backend is available/configured.
        has_any = bool(Z_IMAGE_TURBO_BASE_URL or OVIS_IMAGE_7B_BASE_URL)
        if _a1111_health_check(timeout_s=1.5).get("ok") is True:
            has_any = True
        if not has_any:
            preflight_error = {
                "error": "No image backends configured",
                "details": "Configure A1111 or set PAKNA_Z_IMAGE_TURBO_URL/PAKNA_OVIS_IMAGE_7B_URL",
                "hint": "Start Automatic1111 (webui --api) or configure OpenAI-compatible image endpoints",
            }
    elif _image_model_uses_a1111(low_model):
        preflight = _a1111_health_check(timeout_s=2.5)
        if preflight.get("ok") is not True:
            preflight_error = {
                "error": preflight.get("error") or "Image backend unreachable",
                "details": preflight.get("details") or "",
                "hint": preflight.get("hint")
                or f"Start Automatic1111 with API enabled (webui --api) and ensure it's reachable on {A1111_BASE_URL}",
                "backend": preflight.get("backend"),
                "url": preflight.get("url"),
                "kind": preflight.get("kind"),
                **({"autostart": preflight.get("autostart")} if isinstance(preflight.get("autostart"), dict) else {}),
                **(
                    {"autostartError": preflight.get("autostartError")}
                    if isinstance(preflight.get("autostartError"), str) and preflight.get("autostartError")
                    else {}
                ),
            }

    stream = StreamRequest.objects.create(
        kind=StreamRequest.Kind.IMAGE,
        payload={
            "model": model,
            "prompt": prompt,
            "negativePrompt": negative_prompt,
            "initImageDataUrl": init_image_data_url,
            "initImagePath": init_image_path,
            "denoisingStrength": denoise_val,
            "seed": seed_val,
            "numImages": n,
            "steps": steps_val,
            "width": width_val,
            "height": height_val,
            "cfgScale": cfg_scale_val,
            "samplerName": sampler_name_val,
            "preset": preset_val,
            "timeoutMs": t_ms,
            "__preflightError": preflight_error,
        },
    )
    return JsonResponse({"id": str(stream.id)})


def image_generate_stream(request):
    """GET /api/image/generate/stream/?id=... -> SSE progress + image events."""
    stream_id = request.GET.get("id")
    if not stream_id:
        return JsonResponse({"error": "id is required"}, status=400)

    try:
        sr = StreamRequest.objects.get(id=stream_id, kind=StreamRequest.Kind.IMAGE)
    except Exception:
        return JsonResponse({"error": "stream not found"}, status=404)

    payload = sr.payload if isinstance(sr.payload, dict) else {}
    model = (payload.get("model") or "").strip()
    prompt = (payload.get("prompt") or "").strip()
    preflight_error = payload.get("__preflightError") if isinstance(payload.get("__preflightError"), dict) else None

    init_image_data_url = payload.get("initImageDataUrl")
    init_image_data_url = init_image_data_url.strip() if isinstance(init_image_data_url, str) and init_image_data_url.strip() else None
    init_image_path = payload.get("initImagePath")
    init_image_path = init_image_path.strip() if isinstance(init_image_path, str) and init_image_path.strip() else None
    denoising_strength = payload.get("denoisingStrength")
    denoise_val: float | None = float(denoising_strength) if isinstance(denoising_strength, (int, float)) else None
    if denoise_val is not None:
        denoise_val = max(0.05, min(0.95, denoise_val))

    preset = payload.get("preset")
    preset_val = _normalize_image_preset(preset) if isinstance(preset, str) and preset.strip() else None

    prompt_ctx = payload.get("promptContext") if isinstance(payload.get("promptContext"), dict) else None
    if prompt_ctx:
        vs = prompt_ctx.get("visionSummary") if isinstance(prompt_ctx.get("visionSummary"), str) else None
        fa = prompt_ctx.get("finalAnswer") if isinstance(prompt_ctx.get("finalAnswer"), str) else None

        # Best-effort compression; on failure, keep the deterministic fallback prompt.
        compressed = _compress_sd_prompt_via_ollama(vision_summary=vs, final_answer=fa)
        if compressed:
            prompt = compressed
        elif not prompt:
            prompt = _build_sd_prompt_from_vision_and_final(vs, fa).strip()
    negative_prompt = payload.get("negativePrompt")
    negative_prompt = negative_prompt.strip() if isinstance(negative_prompt, str) and negative_prompt.strip() else None
    seed = payload.get("seed")
    seed_val: int | None = seed if isinstance(seed, int) else None
    num_images = payload.get("numImages")
    n = int(num_images) if isinstance(num_images, int) else 1
    n = max(1, min(4, n))

    steps = payload.get("steps")
    steps_val: int | None = int(steps) if isinstance(steps, int) else None
    if steps_val is not None:
        steps_val = max(1, min(100, steps_val))

    width = payload.get("width")
    width_val: int | None = int(width) if isinstance(width, int) else None
    if width_val is not None:
        width_val = max(64, min(2048, width_val))

    height = payload.get("height")
    height_val: int | None = int(height) if isinstance(height, int) else None
    if height_val is not None:
        height_val = max(64, min(2048, height_val))

    cfg_scale = payload.get("cfgScale")
    cfg_scale_val: float | None = float(cfg_scale) if isinstance(cfg_scale, (int, float)) else None
    if cfg_scale_val is not None:
        cfg_scale_val = max(1.0, min(30.0, cfg_scale_val))

    sampler_name = payload.get("samplerName")
    sampler_name_val = sampler_name.strip() if isinstance(sampler_name, str) and sampler_name.strip() else None
    timeout_ms = payload.get("timeoutMs")
    t_ms = int(timeout_ms) if isinstance(timeout_ms, int) else 240_000
    t_ms = max(10_000, min(600_000, t_ms))

    # Apply preset defaults for any missing tuning values.
    if preset_val:
        preset_defaults = _image_preset_defaults(preset_val, model)
        if steps_val is None and isinstance(preset_defaults.get("steps"), int):
            steps_val = preset_defaults["steps"]
        if width_val is None and isinstance(preset_defaults.get("width"), int):
            width_val = preset_defaults["width"]
        if height_val is None and isinstance(preset_defaults.get("height"), int):
            height_val = preset_defaults["height"]
        if cfg_scale_val is None and isinstance(preset_defaults.get("cfgScale"), (int, float)):
            cfg_scale_val = float(preset_defaults["cfgScale"])
        if sampler_name_val is None and isinstance(preset_defaults.get("samplerName"), str):
            sampler_name_val = preset_defaults["samplerName"]
        if timeout_ms is None and isinstance(preset_defaults.get("timeoutMs"), int):
            t_ms = max(10_000, min(600_000, int(preset_defaults["timeoutMs"])))

    if not model or not prompt:
        return JsonResponse({"error": "invalid stream payload"}, status=400)

    # If we already know the backend is down, fail fast with a clear SSE error.
    if preflight_error:
        def gen_preflight():
            yield _sse("start", {"model": model})
            yield _sse(
                "image_error",
                {
                    "model": model,
                    "error": preflight_error.get("error") or "Image backend unreachable",
                    "details": (preflight_error.get("details") or "")[:2000],
                    "hint": preflight_error.get("hint") or "",
                    **(
                        {"autostart": preflight_error.get("autostart")}
                        if isinstance(preflight_error.get("autostart"), dict)
                        else {}
                    ),
                    **(
                        {"autostartError": preflight_error.get("autostartError")}
                        if isinstance(preflight_error.get("autostartError"), str)
                        and preflight_error.get("autostartError")
                        else {}
                    ),
                },
            )
            yield _sse(
                "end",
                {
                    "model": model,
                    "ok": False,
                    "error": preflight_error.get("error") or "Image backend unreachable",
                },
            )

        resp = StreamingHttpResponse(gen_preflight(), content_type="text/event-stream")
        resp["Cache-Control"] = "no-cache"
        resp["X-Accel-Buffering"] = "no"
        return resp

    # Re-check A1111 reachability only if the requested model uses it.
    if _image_model_uses_a1111(model) and not _is_image_council_model(model):
        hc = _a1111_health_check(timeout_s=2.5)
        if hc.get("ok") is not True:
            def gen_down():
                yield _sse("start", {"model": model})
                yield _sse(
                    "image_error",
                    {
                        "model": model,
                        "error": hc.get("error") or "Image backend unreachable",
                        "details": (hc.get("details") or "")[:2000],
                        "hint": hc.get("hint")
                        or f"Start Automatic1111 with API enabled (webui --api) and ensure it's reachable on {A1111_BASE_URL}",
                        **({"autostart": hc.get("autostart")} if isinstance(hc.get("autostart"), dict) else {}),
                        **(
                            {"autostartError": hc.get("autostartError")}
                            if isinstance(hc.get("autostartError"), str) and hc.get("autostartError")
                            else {}
                        ),
                    },
                )
                yield _sse(
                    "end",
                    {
                        "model": model,
                        "ok": False,
                        "error": hc.get("error") or "Image backend unreachable",
                    },
                )

            resp = StreamingHttpResponse(gen_down(), content_type="text/event-stream")
            resp["Cache-Control"] = "no-cache"
            resp["X-Accel-Buffering"] = "no"
            return resp

    q: Queue[tuple[str, dict] | None] = Queue()
    _start_image_generation_thread(
        q=q,
        model=model,
        prompt=prompt,
        negative_prompt=negative_prompt,
        init_image_data_url=init_image_data_url,
        init_image_path=init_image_path,
        denoising_strength=denoise_val,
        seed=seed_val,
        num_images=n,
        steps=steps_val,
        width=width_val,
        height=height_val,
        cfg_scale=cfg_scale_val,
        sampler_name=sampler_name_val,
        timeout_ms=t_ms,
    )

    def gen():
        # If the producer is slow, keep the connection alive.
        while True:
            try:
                item = q.get(timeout=15)
            except Empty:
                yield ": ping\n\n"
                continue

            if item is None:
                break
            event, data = item
            yield _sse(event, data)
            if event == "end":
                # Drain any queued tail quickly (best-effort) then close.
                try:
                    while True:
                        tail = q.get_nowait()
                        if tail is None:
                            break
                        e2, d2 = tail
                        yield _sse(e2, d2)
                except Exception:
                    pass
                break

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

    prompt_for_deliberation = prompt
    web_ctx = _maybe_build_web_context(body, fallback_query=prompt)
    if web_ctx:
        prompt_for_deliberation = _attach_web_context(prompt_for_deliberation, web_ctx)

    rag_ctx = _maybe_build_rag_context(body)
    if rag_ctx:
        prompt_for_deliberation = _attach_rag_context(prompt_for_deliberation, rag_ctx)
    prompt_with_context = _build_contextual_prompt(prompt_for_deliberation, history)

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
                {"num_predict": NUM_PREDICT_ANSWER},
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
        critique_prompt = _build_critique_prompt(reviewer, prompt_for_deliberation, ok_answers, history)
        out = _ollama_generate_safe(reviewer, critique_prompt, {"num_predict": NUM_PREDICT_CRITIQUE})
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
    final_prompt = _build_final_prompt(prompt_for_deliberation, best_model, ok_answers, ok_critiques, history)
    final_out = _ollama_generate_safe(best_model, final_prompt, {"num_predict": NUM_PREDICT_FINAL})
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


@csrf_exempt
def rag_index(request):
    """POST /api/rag/index/ -> lists files in a local directory for the RAG panel.

    Note: this does NOT do embeddings or retrieval yet; it only indexes (lists) files.
    """

    if request.method != "POST":
        return JsonResponse({"ok": False, "error": "Method not allowed"}, status=405)

    try:
        raw = (request.body or b"").decode("utf-8")
        body = json.loads(raw) if raw.strip() else {}
    except Exception:
        return JsonResponse({"ok": False, "error": "Invalid JSON body"}, status=400)

    directory_path = body.get("directoryPath")
    if not isinstance(directory_path, str) or not directory_path.strip():
        return JsonResponse({"ok": False, "error": "directoryPath is required"}, status=400)

    try:
        resolved_dir = _resolve_rag_directory(directory_path)
    except FileNotFoundError as exc:
        return JsonResponse({"ok": False, "error": "Directory not found", "details": str(exc)}, status=404)
    except PermissionError:
        return JsonResponse(
            {
                "ok": False,
                "error": "Directory is not allowed",
                "allowedRoots": [str(r) for r in _rag_allowed_roots()],
            },
            status=403,
        )
    except Exception as exc:
        return JsonResponse({"ok": False, "error": "Invalid directory", "details": str(exc)}, status=400)

    files, truncated = _scan_directory_files(resolved_dir, max_files=1000)

    # Persist index (best-effort)
    try:
        RagIndex.objects.update_or_create(
            directory_path=str(resolved_dir),
            defaults={"files": files, "truncated": truncated},
        )
    except Exception:
        pass

    return JsonResponse({"ok": True, "directoryPath": str(resolved_dir), "files": files, "truncated": truncated})


def spa_index(request, path: str | None = None):
    """Serve the built React app (frontend/dist/index.html) via Django.

    Accepts an optional `path` kwarg so the same view can be used as a catch-all
    for client-side routes (e.g., /app, /app/foo).
    """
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
