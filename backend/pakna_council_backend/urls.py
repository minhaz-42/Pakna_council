from django.contrib import admin
from django.urls import include, path
from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path("admin/", admin.site.urls),
    # video_engine is optional and may require external deps (redis). Attempt to
    # import its urlconf and only include it when available to avoid import-time
    # failures during checks/tests in minimal environments.
]

try:
    import importlib
    importlib.import_module("video_engine.urls")
    urlpatterns.append(path("api/video/", include("video_engine.urls")))
except Exception:
    # Optional app not available or missing dependencies; skip including its urls.
    pass

# Note: don't include the SPA catch-all here yet — add it after static routes

# Serve media files in development
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

# Include the main app (SPA) routes after static/media so the SPA catch-all
# doesn't intercept requests to `/media/` or other static files.
urlpatterns += [
    path("", include("app.urls")),
]
