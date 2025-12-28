from __future__ import annotations

from django.contrib import admin

from django.contrib.auth import get_user_model
from .models import ChatMessage, ChatSession, CouncilRun, RagIndex, StreamRequest, UserProfile

User = get_user_model()


@admin.register(ChatSession)
class ChatSessionAdmin(admin.ModelAdmin):
    list_display = ("title", "created_at", "id")
    search_fields = ("title",)
    ordering = ("-created_at",)


@admin.register(ChatMessage)
class ChatMessageAdmin(admin.ModelAdmin):
    list_display = ("created_at", "role", "session", "model_id", "model_tag", "verdict")
    list_filter = ("role", "verdict")
    search_fields = ("text", "model_id", "model_tag")
    ordering = ("-created_at",)


@admin.register(CouncilRun)
class CouncilRunAdmin(admin.ModelAdmin):
    list_display = ("created_at", "id")
    search_fields = ("prompt",)
    ordering = ("-created_at",)


@admin.register(StreamRequest)
class StreamRequestAdmin(admin.ModelAdmin):
    list_display = ("created_at", "kind", "id")
    list_filter = ("kind",)
    ordering = ("-created_at",)


@admin.register(RagIndex)
class RagIndexAdmin(admin.ModelAdmin):
    list_display = ("updated_at", "directory_path", "truncated")
    search_fields = ("directory_path",)
    ordering = ("-updated_at",)


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "display_name", "created_at")
    search_fields = ("display_name", "user__username")
    ordering = ("-created_at",)