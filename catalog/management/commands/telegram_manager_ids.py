import json
from urllib.error import URLError
from urllib.request import urlopen

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Show Telegram chat IDs for recent messages to the configured bot."

    def handle(self, *args, **options):
        if not settings.TELEGRAM_BOT_TOKEN:
            raise CommandError("Set TELEGRAM_BOT_TOKEN in .env first.")
        url = f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/getUpdates?limit=100"
        try:
            with urlopen(url, timeout=10) as response:
                result = json.loads(response.read().decode("utf-8"))
        except (URLError, TimeoutError, ValueError) as error:
            raise CommandError("Could not read Telegram updates. Check network and bot token.") from error
        if not result.get("ok"):
            raise CommandError("Telegram rejected getUpdates. If a webhook is set, remove it temporarily first.")

        chats = {}
        for update in result.get("result", []):
            message = update.get("message", {})
            chat = message.get("chat", {})
            chat_id = chat.get("id")
            if chat_id is not None:
                chats[str(chat_id)] = " ".join(filter(None, [chat.get("first_name"), chat.get("last_name")])) or chat.get("title", "Telegram chat")
        if not chats:
            self.stdout.write("No messages yet. Send /start to the bot from the manager account, then run this command again.")
            return
        for chat_id, title in chats.items():
            self.stdout.write(f"{title}: {chat_id}")
        self.stdout.write("Put the desired ID(s), comma-separated, into TELEGRAM_MANAGER_CHAT_IDS in .env.")
