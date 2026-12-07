from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("catalog", "0023_alter_lead_tracking_status"),
    ]

    operations = [
        migrations.AddField(
            model_name="customerprofile",
            name="password_reset_nonce",
            field=models.CharField(blank=True, max_length=64, verbose_name="Версия ссылок сброса пароля"),
        ),
        migrations.CreateModel(
            name="PasswordRecoveryRequest",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("status", models.CharField(choices=[("pending", "Ожидает менеджера"), ("issued", "Ссылка создана"), ("completed", "Завершён")], default="pending", max_length=12, verbose_name="Статус")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="Создан")),
                ("issued_at", models.DateTimeField(blank=True, null=True, verbose_name="Ссылка создана")),
                ("completed_at", models.DateTimeField(blank=True, null=True, verbose_name="Завершён")),
                ("issued_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="issued_password_recovery_links", to=settings.AUTH_USER_MODEL, verbose_name="Ссылку создал")),
                ("user", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="password_recovery_requests", to=settings.AUTH_USER_MODEL)),
            ],
            options={
                "verbose_name": "запрос на восстановление пароля",
                "verbose_name_plural": "запросы на восстановление пароля",
                "ordering": ["-created_at"],
            },
        ),
    ]
