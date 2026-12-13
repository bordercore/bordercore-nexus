from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("lumen", "0003_generationjob_environment"),
    ]

    operations = [
        migrations.AddField(
            model_name="lumenpreferences",
            name="reasoning_effort",
            field=models.CharField(blank=True, db_default="", default="", max_length=16),
        ),
        migrations.AddField(
            model_name="lessonversion",
            name="reasoning_effort",
            field=models.CharField(blank=True, db_default="", default="", max_length=16),
        ),
    ]
