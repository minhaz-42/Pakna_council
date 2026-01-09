from django.urls import path, re_path

from . import views


urlpatterns = [
    path("api/db/sessions/", views.db_sessions, name="db-sessions"),
    path("api/db/sessions/<uuid:session_id>/messages/", views.db_session_messages, name="db-session-messages"),
    path("api/health/", views.health_check, name="health"),
    path("api/pillars/", views.pillars, name="pillars"),
    path("api/rag/index/", views.rag_index, name="rag-index"),
    path("api/chat/", views.chat, name="chat"),
    path("api/chat/stream/start/", views.chat_stream_start, name="chat-stream-start"),
    path("api/chat/stream/", views.chat_stream, name="chat-stream"),
    path("api/council/", views.council, name="council"),
    path("api/council/stream/start/", views.council_stream_start, name="council-stream-start"),
    path("api/council/stream/", views.council_stream, name="council-stream"),

    path("api/math-council/models/", views.math_council_models, name="math-council-models"),
    path("api/math-council/stream/start/", views.math_council_stream_start, name="math-council-stream-start"),
    path("api/math-council/stream/", views.math_council_stream, name="math-council-stream"),

    path("api/vision/upload/", views.vision_upload, name="vision-upload"),
    
    # Authentication
    path("api/auth/register/", views.api_register, name="api-register"),
    path("api/auth/login/", views.api_login, name="api-login"),
    path("api/auth/logout/", views.api_logout, name="api-logout"),
    path("api/auth/me/", views.api_me, name="api-me"),
    path("api/auth/profile/", views.api_profile, name="api-profile"),
    path("api/vision/reasoning/start/", views.vision_reasoning_start, name="vision-reasoning-start"),
    path("api/vision/stream/", views.vision_stream, name="vision-stream"),

    path("api/image/health/", views.image_health, name="image-health"),
    path("api/image/generate/start/", views.image_generate_start, name="image-generate-start"),
    path("api/image/generate/stream/", views.image_generate_stream, name="image-generate-stream"),

    re_path(r"^assets/(?P<path>.*)$", views.frontend_assets, name="frontend-assets"),
    re_path(r"^(?P<path>favicon\.ico|vite\.svg)$", views.frontend_root_file, name="frontend-root-file"),

    path("", views.spa_index, name="spa"),
]

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt


def _vision_wrapper(view_name):
    """Wrapper that defers importing vision code until request time.

    Keeps URLs registered even when optional vision deps are missing.
    """

    @csrf_exempt
    def _view(request, *args, **kwargs):
        try:
            from . import vision_views
        except Exception:
            return JsonResponse(
                {
                    "error": "Vision pipeline dependencies not installed. Install with: pip install opencv-python ultralytics torch torchvision numpy"
                },
                status=503,
            )

        view = getattr(vision_views, view_name)
        return view(request, *args, **kwargs)

    return _view


# Register vision routes before SPA catch-all so they are matched first
urlpatterns += [
    path("api/vision/analyze/start/", _vision_wrapper("vision_analyze_start"), name="vision-analyze-start"),
    path("api/vision/analyze/status/", _vision_wrapper("vision_analyze_status"), name="vision-analyze-status"),
    path("api/vision/analyze/result/", _vision_wrapper("vision_analyze_result"), name="vision-analyze-result"),
]

# Vision Council routes: optional module that may depend on heavy deps.
def _vision_council_wrapper(view_name):
    @csrf_exempt
    def _view(request, *args, **kwargs):
        try:
            from .vision_council import views as vision_council_views
        except Exception:
            return JsonResponse(
                {"error": "Vision Council dependencies not installed."}, status=503
            )
        view = getattr(vision_council_views, view_name)
        return view(request, *args, **kwargs)

    return _view

# Register council routes
urlpatterns += [
    path("api/vision-council/upload/", _vision_council_wrapper("upload_image"), name="vision-council-upload"),
    path("api/vision-council/stream/start/", _vision_council_wrapper("start_council_session"), name="vision-council-stream-start"),
    path("api/vision-council/stream/", _vision_council_wrapper("stream_council"), name="vision-council-stream"),
]

# Catch-all for client-side SPA routes (serve index.html for paths like /app, /app/anything)
urlpatterns += [
    re_path(r"^(?P<path>.*)$", views.spa_index, name="spa-catchall"),
]
