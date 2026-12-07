import secrets

from django.db import transaction

from .models import Lead, TelegramConversation, TelegramMessage


def create_site_conversation(lead):
    """Represent a website inquiry in the manager conversations inbox."""
    with transaction.atomic():
        conversation, created = TelegramConversation.objects.get_or_create(
            lead=lead,
            defaults={
                "chat_id": None,
                "telegram_link_token": secrets.token_urlsafe(24),
                "origin": TelegramConversation.Origin.WEBSITE,
                "name": lead.name,
                "phone": lead.phone,
                "stage": TelegramConversation.Stage.WAITING,
            },
        )
        if not conversation.telegram_link_token:
            conversation.telegram_link_token = secrets.token_urlsafe(24)
            conversation.save(update_fields=["telegram_link_token", "updated_at"])
        if created:
            contact = lead.phone if lead.contact_method == Lead.ContactMethod.PHONE else lead.telegram_username
            lines = ["Заявка с сайта", f"Имя: {lead.name}", f"Контакт: {contact or 'не указан'}"]
            if lead.email:
                lines.append(f"Email: {lead.email}")
            if lead.vehicle_id:
                lines.append(f"Автомобиль: {lead.vehicle}")
            if lead.estimate_id:
                lines.append(f"Расчёт: {lead.estimate.total_byn} BYN (≈ ${lead.estimate.total_usd} USD)")
            if lead.message:
                lines.append(f"Комментарий: {lead.message}")
            TelegramMessage.objects.create(
                conversation=conversation,
                direction=TelegramMessage.Direction.IN,
                text="\n".join(lines),
            )
        return conversation
