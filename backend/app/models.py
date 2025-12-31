from __future__ import annotations

import uuid

from django.db import models
from django.conf import settings


# NOTE: We keep auth integration minimal and modular. The UserProfile extends the
# built-in user model with optional display fields and per-user preferences.
# This is the first step toward full account support and ties user-owned
# resources (sessions/messages) to authenticated users.


class ChatSession(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    # Optional link to an authenticated user. Null means an anonymous/local session.
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="sessions")

    title = models.CharField(max_length=200, default="Council session")
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:  # pragma: no cover
        owner = getattr(self.user, "username", "anonymous")
        return f"{self.title} ({owner})"

class ChatMessage(models.Model):
    class Role(models.TextChoices):
        USER = "user", "User"
        MODEL = "model", "Model"

    class Verdict(models.TextChoices):
        UNMARKED = "unmarked", "Unmarked"
        CORRECT = "correct", "Correct"
        WRONG = "wrong", "Wrong"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(ChatSession, on_delete=models.CASCADE, related_name="messages")

    # Optional link to the authoring user (for role==USER). Null for model or system messages.
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="messages")

    role = models.CharField(max_length=20, choices=Role.choices)

    # For role="model" messages (optional for system-style messages like final answer)
    model_id = models.CharField(max_length=100, blank=True, default="")
    model_tag = models.CharField(max_length=100, blank=True, default="")

    text = models.TextField(blank=True, default="")
    verdict = models.CharField(max_length=20, choices=Verdict.choices, default=Verdict.UNMARKED)

    # Store timings/tokens, etc.
    metrics = models.JSONField(default=dict, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)


class CouncilRun(models.Model):
    """Persists a full council deliberation result (answers, critiques, final)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    prompt = models.TextField()
    model_tags = models.JSONField(default=list, blank=True)  # list[str]

    # Raw response payloads (keeps implementation flexible)
    answers = models.JSONField(default=list, blank=True)
    critiques = models.JSONField(default=list, blank=True)
    final = models.JSONField(default=dict, blank=True)

    # Optional link to UI session if/when we wire it
    session = models.ForeignKey(
        ChatSession,
        on_delete=models.SET_NULL,
        related_name="council_runs",
        null=True,
        blank=True,
    )


class StreamRequest(models.Model):
    """Persists streaming request payloads for SSE endpoints.

    This enables a 2-step flow:
            1) POST */stream/start/ -> returns stream id
            2) GET  */stream/?id=... -> opens SSE and streams tokens
    """

    class Kind(models.TextChoices):
        CHAT = "chat", "Chat"
        COUNCIL = "council", "Council"
        MATH_COUNCIL = "math_council", "Math Council"
        IMAGE = "image", "Image"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    payload = models.JSONField(default=dict, blank=True)


class RagIndex(models.Model):
    """Persists RAG directory indexing results.

    This records which files exist in a directory at a point in time.
    (Embeddings/retrieval are not implemented yet; this supports the UI + auditing.)
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    directory_path = models.TextField(unique=True)
    files = models.JSONField(default=list, blank=True)  # list[{name,sizeBytes}]
    truncated = models.BooleanField(default=False)


class VisionAnalysisJob(models.Model):
    """Vision pipeline job for video analysis and generation."""
    
    STATUS_CHOICES = [
        ("queued", "Queued"),
        ("extracting", "Extracting frames"),
        ("analyzing", "Analyzing frames"),
        ("generating", "Generating video"),
        ("complete", "Complete"),
        ("failed", "Failed"),
        ("cancelled", "Cancelled"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    
    # Input video
    video_file = models.FileField(upload_to="vision_inputs/", null=True, blank=True)
    video_source = models.CharField(
        max_length=20,
        choices=[("upload", "Upload"), ("webcam", "Webcam"), ("multicam", "Multi-camera")],
        default="upload"
    )

    # Multi-camera (laptop) capture
    camera_indices = models.JSONField(default=list, blank=True)
    
    # Parameters
    target_fps = models.FloatField(default=15.0)
    max_duration = models.FloatField(default=10.0)  # seconds
    enable_yolo = models.BooleanField(default=True)
    enable_council = models.BooleanField(default=False)
    council_models = models.JSONField(default=list, blank=True)
    enable_emotion = models.BooleanField(default=False)
    annotate_output = models.BooleanField(default=True)
    interpolate_frames = models.BooleanField(default=False)
    
    # Status & results
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default="queued")
    analysis_result = models.JSONField(null=True, blank=True)
    output_video = models.FileField(upload_to="vision_outputs/", null=True, blank=True)
    error = models.TextField(null=True, blank=True)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"VisionJob {self.id} ({self.status})"


class UserProfile(models.Model):
    """Optional per-user profile metadata. Kept independent of auth
    implementation details so importing this model doesn't force auth changes.

    - display_name: friendly name shown in UI
    - avatar_url: optional URL or storage path
    - preferences: a JSON blob for theme, default council, etc.
    """

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    display_name = models.CharField(max_length=100, blank=True, default="")
    avatar_url = models.CharField(max_length=500, blank=True, default="")
    preferences = models.JSONField(default=dict, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:  # pragma: no cover
        return self.display_name or getattr(self.user, "username", "")


# Auto-create a UserProfile when a new user is created so downstream code can
# assume a profile exists without needing to check or create it on every call.
from django.db.models.signals import post_save
from django.dispatch import receiver

@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def _ensure_profile(sender, instance, created, **kwargs):
    if created:
        try:
            UserProfile.objects.create(user=instance)
        except Exception:
            # Avoid crashing on edge cases (tests or migration ordering)
            pass
