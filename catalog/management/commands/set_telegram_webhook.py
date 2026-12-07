from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from catalog.telegram_bot import telegram_call


class Command(BaseCommand):
    help = "Register the configured public HTTPS URL as the Telegram webhook."

    def handle(self, *args, **options):
        if not settings.TELEGRAM_BOT_TOKEN:
            raise CommandError("Set TELEGRAM_BOT_TOKEN first.")
        if not settings.TELEGRAM_WEBHOOK_SECRET or not settings.TELEGRAM_PUBLIC_BASE_URL:
            raise CommandError("Set TELEGRAM_WEBHOOK_SECRET and TELEGRAM_PUBLIC_BASE_URL first.")
        url = f"{settings.TELEGRAM_PUBLIC_BASE_URL}/telegram/webhook/{settings.TELEGRAM_WEBHOOK_SECRET}/"
        ok = telegram_call("setWebhook", {
            "url": url,
            "secret_token": settings.TELEGRAM_WEBHOOK_SECRET,
            "allowed_updates": ["message"],
        })
        if not ok:
            raise CommandError("Telegram did not accept the webhook. Check the HTTPS URL and bot token.")
        self.stdout.write(self.style.SUCCESS("Telegram webhook configured."))
