import uuid
from django.db import models
from django.conf import settings


class VideoJob(models.Model):
    STATUS_CHOICES = [
        ("queued", "Queued"),
        ("planning", "Planning"),
        ("submitted", "Submitted"),
        ("running", "Running"),
        ("complete", "Complete"),
        ("failed", "Failed"),
        ("cancelled", "Cancelled"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    prompt = models.TextField()
    plan = models.JSONField(null=True, blank=True)
    backend = models.CharField(max_length=128, default="runpod")
    params = models.JSONField(null=True, blank=True)
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default="queued")
    result_url = models.URLField(null=True, blank=True)
    error = models.TextField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"VideoJob {self.id} ({self.status})"
