from django.contrib import admin
from .models import VideoJob


@admin.register(VideoJob)
class VideoJobAdmin(admin.ModelAdmin):
    list_display = ("id", "status", "backend", "created_at")
    readonly_fields = ("created_at", "updated_at")
