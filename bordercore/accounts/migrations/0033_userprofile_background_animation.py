from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0032_userprofile_lumen_theme")]

    operations = [
        migrations.AddField(
            model_name="userprofile",
            name="background_animation",
            field=models.CharField(
                max_length=32,
                default="none",
                choices=[
                    ("none", "None"),
                    ("aurora", "Aurora"),
                    ("aurora-stars", "Aurora with stars"),
                ],
            ),
        ),
    ]
