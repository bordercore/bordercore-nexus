import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("quantified_self", "0003_sleepsession_sleepinterval_and_more"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="StepReading",
            fields=[
                (
                    "id",
                    models.AutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "uuid",
                    models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
                ),
                (
                    "external_id",
                    models.CharField(blank=True, max_length=200, null=True),
                ),
                ("note", models.TextField(blank=True)),
                ("excluded", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("modified_at", models.DateTimeField(auto_now=True)),
                ("date", models.DateField()),
                ("time", models.TimeField(blank=True, null=True)),
                (
                    "timezone",
                    models.CharField(default="America/New_York", max_length=64),
                ),
                ("occurred_at", models.DateTimeField(blank=True, null=True)),
                ("value", models.PositiveIntegerField()),
                ("ended_at", models.DateTimeField(blank=True, null=True)),
                (
                    "import_batch",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        to="quantified_self.importbatch",
                    ),
                ),
                (
                    "source",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        to="quantified_self.datasource",
                    ),
                ),
                (
                    "user",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ["-date", "-time", "-id"],
                "abstract": False,
                "indexes": [
                    models.Index(
                        fields=["user", "date"], name="quantified__user_id_c1a105_idx"
                    )
                ],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("source", "external_id"),
                        name="stepreading_source_event",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("value__gte", 0), ("value__lt", 1000000)),
                        name="qs_steps_value",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            ("ended_at__isnull", True),
                            models.Q(
                                ("occurred_at__isnull", False),
                                ("ended_at__gte", models.F("occurred_at")),
                            ),
                            _connector="OR",
                        ),
                        name="qs_steps_order",
                    ),
                ],
            },
        ),
    ]
