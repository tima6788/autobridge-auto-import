import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("catalog", "0002_site_features")]
    operations = [
        migrations.AlterField(
            model_name="lead",
            name="email",
            field=models.EmailField(blank=True, max_length=254, verbose_name="Email"),
        ),
        migrations.CreateModel(
            name="TelegramConversation",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("chat_id", models.CharField(max_length=80, unique=True, verbose_name="Telegram chat ID")),
                ("name", models.CharField(blank=True, max_length=120, verbose_name="Имя клиента")),
                ("phone", models.CharField(blank=True, max_length=40, verbose_name="Телефон")),
                ("stage", models.CharField(choices=[("name", "Ожидает имя"), ("phone", "Ожидает телефон"), ("waiting", "Ожидает менеджера"), ("manager", "Менеджер подключился")], default="name", max_length=20, verbose_name="Этап")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="Последнее сообщение")),
                ("lead", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="telegram_conversation", to="catalog.lead")),
            ],
            options={"verbose_name": "диалог Telegram", "verbose_name_plural": "диалоги Telegram", "ordering": ["-updated_at"]},
        ),
        migrations.CreateModel(
            name="TelegramMessage",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("direction", models.CharField(choices=[("in", "От клиента"), ("out", "От автосалона")], max_length=3, verbose_name="Направление")),
                ("text", models.TextField(verbose_name="Сообщение")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="Дата")),
                ("conversation", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="messages", to="catalog.telegramconversation")),
            ],
            options={"verbose_name": "сообщение Telegram", "verbose_name_plural": "сообщения Telegram", "ordering": ["created_at"]},
        ),
    ]
