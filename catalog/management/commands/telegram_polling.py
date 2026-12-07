import json
import logging
import os
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from catalog.telegram_bot import process_update

logger = logging.getLogger(__name__)


@contextmanager
def polling_lock():
    """Allow only one local getUpdates consumer for this project directory."""
    lock_file = Path(settings.BASE_DIR) / ".telegram_polling.lock"
    handle = lock_file.open("a+b")
    try:
        handle.seek(0, os.SEEK_END)
        if handle.tell() == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (OSError, BlockingIOError) as error:
        handle.close()
        raise CommandError("Telegram polling уже запущен для этого проекта. Оставьте только один экземпляр.") from error
    try:
        yield
    finally:
        try:
            handle.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


class Command(BaseCommand):
    help = "Receive Telegram bot updates with long polling for local development."

    def handle(self, *args, **options):
        if not settings.TELEGRAM_BOT_TOKEN:
            raise CommandError("Set TELEGRAM_BOT_TOKEN in .env first.")

        with polling_lock():
            self.run_polling()

    def run_polling(self):
        endpoint = f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/getUpdates"
        offset = None
        self.stdout.write(self.style.SUCCESS("Telegram long polling is running. Press Ctrl+C to stop."))

        while True:
            payload = {"timeout": 25, "allowed_updates": ["message"]}
            if offset is not None:
                payload["offset"] = offset
            request = Request(
                endpoint,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urlopen(request, timeout=35) as response:
                    result = json.loads(response.read().decode("utf-8"))
                if not result.get("ok"):
                    logger.error("Telegram polling returned an API error; retrying.")
                    time.sleep(3)
                    continue
                for update in result.get("result", []):
                    update_id = update.get("update_id")
                    processed = False
                    for attempt in range(3):
                        try:
                            process_update(update)
                            processed = True
                            break
                        except Exception as error:
                            logger.error("Telegram update %s failed (%s), attempt %s/3.", update_id, type(error).__name__, attempt + 1)
                            if attempt < 2:
                                time.sleep(attempt + 1)
                    if not processed:
                        # Do not advance the Telegram offset: retry this update on the next poll.
                        break
                    if update_id is not None:
                        offset = update_id + 1
            except KeyboardInterrupt:
                self.stdout.write("Telegram long polling stopped.")
                return
            except (HTTPError, URLError, TimeoutError, ValueError, OSError):
                # Do not log request URLs: they contain the bot token.
                logger.warning("Telegram polling connection failed; retrying.")
                time.sleep(3)
