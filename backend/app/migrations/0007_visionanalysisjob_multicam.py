from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("app", "0006_visionanalysisjob_council"),
    ]

    operations = [
        migrations.AddField(
            model_name="visionanalysisjob",
            name="camera_indices",
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AlterField(
            model_name="visionanalysisjob",
            name="video_source",
            field=models.CharField(
                choices=[("upload", "Upload"), ("webcam", "Webcam"), ("multicam", "Multi-camera")],
                default="upload",
                max_length=20,
            ),
        ),
    ]
