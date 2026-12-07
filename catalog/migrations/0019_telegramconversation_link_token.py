import secrets

from django.db import migrations, models


def create_link_tokens(apps, schema_editor):
    Conversation = apps.get_model("catalog", "TelegramConversation")
    db = schema_editor.connection.alias
    for conversation in Conversation.objects.using(db).filter(origin="website", chat_id__isnull=True).iterator():
        conversation.telegram_link_token = secrets.token_urlsafe(24)
        conversation.save(update_fields=["telegram_link_token"], using=db)


class Migration(migrations.Migration):
    dependencies = [("catalog", "0018_website_lead_conversations")]

    operations = [
        migrations.AddField(
            model_name="telegramconversation",
            name="telegram_link_token",
            field=models.CharField(blank=True, max_length=64, null=True, unique=True, verbose_name="Одноразовый токен привязки Telegram"),
        ),
        migrations.RunPython(create_link_tokens, migrations.RunPython.noop),
    ]
