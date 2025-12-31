from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("app", "0005_visionanalysisjob"),
    ]

    operations = [
        migrations.AddField(
            model_name="visionanalysisjob",
            name="enable_council",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="visionanalysisjob",
            name="council_models",
            field=models.JSONField(blank=True, default=list),
        ),
    ]
