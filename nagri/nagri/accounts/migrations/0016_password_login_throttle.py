from django.db import migrations, models
import django.utils.timezone


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0015_address_latitude_address_longitude_and_more"),
    ]

    operations = [
        migrations.CreateModel(
            name="PasswordLoginThrottle",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "scope",
                    models.CharField(
                        choices=[("email", "Email"), ("ip", "IP address")],
                        max_length=5,
                    ),
                ),
                ("identity_digest", models.CharField(max_length=64)),
                (
                    "window_started_at",
                    models.DateTimeField(
                        db_index=True, default=django.utils.timezone.now
                    ),
                ),
                ("failure_count", models.PositiveSmallIntegerField(default=0)),
            ],
        ),
        migrations.AddConstraint(
            model_name="passwordloginthrottle",
            constraint=models.UniqueConstraint(
                fields=("scope", "identity_digest"),
                name="accounts_password_login_scope_digest",
            ),
        ),
    ]
