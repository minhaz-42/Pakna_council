from django.urls import path, re_path

from . import views


urlpatterns = [
    path("api/health/", views.health_check, name="health"),
    path("api/pillars/", views.pillars, name="pillars"),
    path("api/chat/", views.chat, name="chat"),
    path("api/council/", views.council, name="council"),

    re_path(r"^assets/(?P<path>.*)$", views.frontend_assets, name="frontend-assets"),
    re_path(r"^(?P<path>favicon\.ico|vite\.svg)$", views.frontend_root_file, name="frontend-root-file"),

    path("", views.spa_index, name="spa"),
]
