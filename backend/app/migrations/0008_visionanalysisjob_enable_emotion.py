from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("app", "0007_visionanalysisjob_multicam"),
    ]

    operations = [
        migrations.AddField(
            model_name="visionanalysisjob",
            name="enable_emotion",
            field=models.BooleanField(default=False),
        ),
    ]
