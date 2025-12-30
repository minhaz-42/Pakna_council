# Generated migration for VisionAnalysisJob model

from django.db import migrations, models
from django.conf import settings
import django.db.models.deletion
import uuid


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("app", "0004_chatmessage_user_chatsession_user_and_more"),
    ]

    operations = [
        migrations.CreateModel(
            name="VisionAnalysisJob",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                (
                    "video_file",
                    models.FileField(
                        blank=True,
                        null=True,
                        upload_to="vision_inputs/",
                    ),
                ),
                (
                    "video_source",
                    models.CharField(
                        choices=[("upload", "Upload"), ("webcam", "Webcam")],
                        default="upload",
                        max_length=20,
                    ),
                ),
                ("target_fps", models.FloatField(default=15.0)),
                ("max_duration", models.FloatField(default=10.0)),
                ("enable_yolo", models.BooleanField(default=True)),
                ("annotate_output", models.BooleanField(default=True)),
                ("interpolate_frames", models.BooleanField(default=False)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("queued", "Queued"),
                            ("extracting", "Extracting frames"),
                            ("analyzing", "Analyzing frames"),
                            ("generating", "Generating video"),
                            ("complete", "Complete"),
                            ("failed", "Failed"),
                            ("cancelled", "Cancelled"),
                        ],
                        default="queued",
                        max_length=24,
                    ),
                ),
                (
                    "analysis_result",
                    models.JSONField(blank=True, null=True),
                ),
                (
                    "output_video",
                    models.FileField(
                        blank=True,
                        null=True,
                        upload_to="vision_outputs/",
                    ),
                ),
                ("error", models.TextField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "user",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ["-created_at"],
            },
        ),
    ]
