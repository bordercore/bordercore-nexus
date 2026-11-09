from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("lumen", "0002_lesson_accuracy"),
    ]

    operations = [
        migrations.AddField(
            model_name="generationjob",
            name="environment",
            field=models.CharField(db_default="production", max_length=20),
        ),
    ]
