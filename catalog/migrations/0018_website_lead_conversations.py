from django.db import migrations, models


def backfill_site_leads(apps, schema_editor):
    Lead = apps.get_model("catalog", "Lead")
    Conversation = apps.get_model("catalog", "TelegramConversation")
    Message = apps.get_model("catalog", "TelegramMessage")
    db = schema_editor.connection.alias
    leads = Lead.objects.using(db).filter(telegram_conversation__isnull=True).select_related("vehicle", "estimate")
    for lead in leads.iterator():
        conversation = Conversation.objects.using(db).create(
            lead_id=lead.pk,
            chat_id=None,
            origin="website",
            name=lead.name,
            phone=lead.phone,
            stage="waiting",
        )
        contact = lead.phone if lead.contact_method == "phone" else lead.telegram_username
        lines = ["Заявка с сайта", f"Имя: {lead.name}", f"Контакт: {contact or 'не указан'}"]
        if lead.email:
            lines.append(f"Email: {lead.email}")
        if lead.vehicle_id:
            lines.append(f"Автомобиль: {lead.vehicle}")
        if lead.estimate_id:
            lines.append(f"Расчёт: {lead.estimate.total_byn} BYN (≈ ${lead.estimate.total_usd} USD)")
        if lead.message:
            lines.append(f"Комментарий: {lead.message}")
        Message.objects.using(db).create(conversation=conversation, direction="in", text="\n".join(lines))


class Migration(migrations.Migration):
    dependencies = [("catalog", "0017_lead_contact_method_lead_telegram_username_and_more")]

    operations = [
        migrations.AddField(
            model_name="telegramconversation",
            name="origin",
            field=models.CharField(
                choices=[("telegram", "Telegram"), ("website", "Сайт")],
                default="telegram",
                max_length=12,
                verbose_name="Источник обращения",
            ),
        ),
        migrations.AlterField(
            model_name="telegramconversation",
            name="chat_id",
            field=models.CharField(blank=True, max_length=80, null=True, unique=True, verbose_name="Telegram chat ID"),
        ),
        migrations.RunPython(backfill_site_leads, migrations.RunPython.noop),
    ]
