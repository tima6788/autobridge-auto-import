import json
import logging
import mimetypes
import os
import time
from datetime import timedelta
from urllib.parse import quote
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.core.files.base import ContentFile

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import (
    Lead,
    LeadStatusHistory,
    ManagerTelegramAccount,
    TelegramConversation,
    TelegramMessage,
    TelegramUpdateReceipt,
)

logger = logging.getLogger(__name__)
MAX_API_ATTEMPTS = 3
MAX_UPDATE_ATTEMPTS = 3
STALE_UPDATE_AFTER = timedelta(minutes=5)


class TelegramUpdateInProgress(Exception):
    """Ask Telegram to retry an update that another worker currently owns."""


def telegram_call_result(method, payload):
    """Call Telegram with bounded retries and return a safe error code."""
    if not settings.TELEGRAM_BOT_TOKEN:
        return False, "bot_not_configured"

    url = f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/{method}"
    request = Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    last_code = "telegram_api_error"
    for attempt in range(MAX_API_ATTEMPTS):
        try:
            with urlopen(request, timeout=8) as response:
                result = json.loads(response.read().decode("utf-8"))
            if result.get("ok"):
                return True, ""
            error_code = result.get("error_code")
            last_code = f"telegram_{error_code or 'api_error'}"
            retryable = error_code == 429 or (isinstance(error_code, int) and error_code >= 500)
            retry_after = (result.get("parameters") or {}).get("retry_after", 1)
        except HTTPError as error:
            last_code = f"http_{error.code}"
            retryable = error.code == 429 or error.code >= 500
            retry_after = error.headers.get("Retry-After", 1) if error.headers else 1
        except (URLError, TimeoutError, ValueError, OSError):
            last_code = "network_or_response_error"
            retryable = True
            retry_after = 1

        if not retryable or attempt == MAX_API_ATTEMPTS - 1:
            break
        try:
            delay = min(max(float(retry_after), 1.0), 5.0)
        except (TypeError, ValueError):
            delay = 1.0
        time.sleep(delay)

    logger.warning("Telegram API call %s failed (%s).", method, last_code)
    return False, last_code


def telegram_call(method, payload):
    """Compatibility wrapper used by management commands."""
    return telegram_call_result(method, payload)[0]


def send_to_conversation(conversation, text, reply_markup=None):
    payload = {"chat_id": conversation.chat_id, "text": text}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    sent, error_code = telegram_call_result("sendMessage", payload)
    TelegramMessage.objects.create(
        conversation=conversation,
        direction=TelegramMessage.Direction.OUT,
        text=text,
        delivery_status=TelegramMessage.DeliveryStatus.SENT if sent else TelegramMessage.DeliveryStatus.FAILED,
        delivery_error="" if sent else error_code,
    )
    return sent


def send_photo_to_conversation(conversation, uploaded_file, caption=""):
    """Send and archive a manager photo, with an optional Telegram caption."""
    uploaded_file.seek(0)
    content = uploaded_file.read()
    filename = os.path.basename(uploaded_file.name or "photo.jpg").replace('"', "").replace("\r", "").replace("\n", "")[:120]
    mime_type = getattr(uploaded_file, "content_type", "") or mimetypes.guess_type(filename)[0] or "image/jpeg"
    message = TelegramMessage(
        conversation=conversation,
        direction=TelegramMessage.Direction.OUT,
        text=caption or "Фото",
    )
    message.attachment.save(filename, ContentFile(content), save=False)
    if not settings.TELEGRAM_BOT_TOKEN:
        sent, error_code = False, "bot_not_configured"
    else:
        boundary = f"----AutoBridge{int(time.time() * 1000)}"
        fields = [("chat_id", str(conversation.chat_id))]
        if caption:
            fields.append(("caption", caption))
        body = bytearray()
        for key, value in fields:
            body.extend(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\"\r\n\r\n{value}\r\n".encode())
        body.extend(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"{filename.replace(chr(34), '')}\"\r\nContent-Type: {mime_type}\r\n\r\n".encode()
        )
        body.extend(content)
        body.extend(f"\r\n--{boundary}--\r\n".encode())
        request = Request(
            f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/sendPhoto",
            data=bytes(body),
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        sent, error_code = False, "telegram_api_error"
        try:
            with urlopen(request, timeout=30) as response:
                result = json.loads(response.read().decode("utf-8"))
            sent = bool(result.get("ok"))
            if not sent:
                error_code = f"telegram_{result.get('error_code') or 'api_error'}"
        except HTTPError as error:
            error_code = f"http_{error.code}"
        except (URLError, TimeoutError, ValueError, OSError):
            error_code = "network_or_response_error"
        if sent:
            error_code = ""
        else:
            logger.warning("Telegram API call sendPhoto failed (%s).", error_code)
    message.delivery_status = TelegramMessage.DeliveryStatus.SENT if sent else TelegramMessage.DeliveryStatus.FAILED
    message.delivery_error = "" if sent else error_code
    message.save()
    return sent


def _download_telegram_photo(photo_sizes):
    """Download a client's Telegram photo and return (bytes, filename), if available."""
    if not settings.TELEGRAM_BOT_TOKEN or not photo_sizes:
        return None
    try:
        file_id = photo_sizes[-1].get("file_id")
        if not file_id:
            return None
        api_url = f"https://api.telegram.org/bot{settings.TELEGRAM_BOT_TOKEN}/getFile"
        req = Request(api_url, data=json.dumps({"file_id": file_id}).encode(), headers={"Content-Type": "application/json"})
        with urlopen(req, timeout=15) as response:
            result = json.loads(response.read().decode("utf-8"))
        file_path = (result.get("result") or {}).get("file_path")
        if not result.get("ok") or not file_path:
            return None
        file_url = f"https://api.telegram.org/file/bot{settings.TELEGRAM_BOT_TOKEN}/{quote(file_path, safe='/')}"
        with urlopen(Request(file_url), timeout=30) as response:
            if int(response.headers.get("Content-Length") or 0) > 20 * 1024 * 1024:
                return None
            data = response.read(20 * 1024 * 1024 + 1)
        if len(data) > 20 * 1024 * 1024:
            return None
        return data, file_path.rsplit("/", 1)[-1]
    except (HTTPError, URLError, TimeoutError, ValueError, OSError):
        logger.warning("Could not download an incoming Telegram photo.")
        return None


def _manager_chat_ids(lead=None):
    if lead and lead.assigned_to_id:
        account = ManagerTelegramAccount.objects.filter(user_id=lead.assigned_to_id, is_active=True).first()
        return [account.chat_id] if account else []

    ids = list(ManagerTelegramAccount.objects.filter(is_active=True).values_list("chat_id", flat=True))
    ids.extend(settings.TELEGRAM_MANAGER_CHAT_IDS)
    return list(dict.fromkeys(str(chat_id) for chat_id in ids if chat_id))


def notify_managers(lead):
    chat_ids = _manager_chat_ids(lead)
    if not chat_ids:
        lead.telegram_notification_error = "Нет настроенных Telegram-получателей менеджеров."
        lead.save(update_fields=["telegram_notification_error"])
        logger.warning("No Telegram manager recipient configured for lead %s.", lead.pk)
        return False

    car = str(lead.vehicle) if lead.vehicle else "Не выбран"
    estimate = f"\nРасчёт: {lead.estimate.total_byn} BYN (≈ ${lead.estimate.total_usd} USD)" if lead.estimate_id else ""
    text = (
        f"Новая заявка #{lead.pk}\nИмя: {lead.name}\n"
        f"Контакт: {lead.phone if lead.contact_method == Lead.ContactMethod.PHONE else lead.telegram_username} "
        f"({lead.get_contact_method_display()})\n"
        f"Email: {lead.email or 'не указан'}\nАвтомобиль: {car}{estimate}\nКомментарий: {lead.message or '—'}"
    )
    failed = 0
    last_error = ""
    for chat_id in chat_ids:
        sent, error_code = telegram_call_result("sendMessage", {"chat_id": chat_id, "text": text})
        if not sent:
            failed += 1
            last_error = error_code
    lead.telegram_notification_error = (
        f"Не доставлено {failed} из {len(chat_ids)} уведомлений ({last_error})." if failed else ""
    )
    lead.save(update_fields=["telegram_notification_error"])
    return failed == 0


def notify_assigned_manager(lead):
    account = ManagerTelegramAccount.objects.filter(user_id=lead.assigned_to_id, is_active=True).first()
    if not account:
        lead.telegram_notification_error = "У назначенного менеджера не настроен Telegram chat ID."
        lead.save(update_fields=["telegram_notification_error"])
        logger.warning("Assigned manager has no Telegram account for lead %s.", lead.pk)
        return False
    sent, error_code = telegram_call_result(
        "sendMessage",
        {"chat_id": account.chat_id, "text": f"Вам назначена заявка #{lead.pk}: {lead.name}, {lead.phone}. Откройте кабинет AutoBridge для ответа клиенту."},
    )
    lead.telegram_notification_error = "" if sent else f"Не доставлено уведомление назначенному менеджеру ({error_code})."
    lead.save(update_fields=["telegram_notification_error"])
    return sent


def notify_managers_about_message(conversation, text):
    lead = conversation.lead if conversation.lead_id else None
    chat_ids = _manager_chat_ids(lead)
    if not chat_ids:
        conversation.notification_error = "У ответственного менеджера не настроен Telegram chat ID." if lead and lead.assigned_to_id else "Нет настроенных Telegram-получателей менеджеров."
        conversation.save(update_fields=["notification_error", "updated_at"])
        logger.warning("No Telegram recipient for conversation %s.", conversation.pk)
        return False

    lead_number = f"#{conversation.lead_id}" if conversation.lead_id else "без заявки"
    notice = f"Сообщение в Telegram {lead_number} от {conversation.name or conversation.chat_id}:\n{text}"
    failed = 0
    last_error = ""
    for chat_id in chat_ids:
        sent, error_code = telegram_call_result("sendMessage", {"chat_id": chat_id, "text": notice})
        if not sent:
            failed += 1
            last_error = error_code
    conversation.notification_error = f"Не доставлено {failed} из {len(chat_ids)} уведомлений ({last_error})." if failed else ""
    conversation.save(update_fields=["notification_error", "updated_at"])
    return failed == 0


def _claim_update(update_id):
    now = timezone.now()
    try:
        receipt, created = TelegramUpdateReceipt.objects.get_or_create(update_id=update_id)
    except IntegrityError:
        receipt = TelegramUpdateReceipt.objects.get(update_id=update_id)
        created = False
    if created:
        return receipt

    with transaction.atomic():
        receipt = TelegramUpdateReceipt.objects.select_for_update().get(pk=receipt.pk)
        if receipt.status == TelegramUpdateReceipt.Status.PROCESSED:
            return None
        if receipt.attempt_count >= MAX_UPDATE_ATTEMPTS:
            return None
        if receipt.status == TelegramUpdateReceipt.Status.PROCESSING and receipt.updated_at > now - STALE_UPDATE_AFTER:
            return None
        receipt.status = TelegramUpdateReceipt.Status.PROCESSING
        receipt.error_code = ""
        receipt.save(update_fields=["status", "attempt_count", "error_code", "updated_at"])
    return receipt


def _connect_site_request(chat_id, token):
    conversation = TelegramConversation.objects.select_related("lead").filter(
        origin=TelegramConversation.Origin.WEBSITE,
        telegram_link_token=token,
    ).first()
    if not conversation or not conversation.lead_id:
        telegram_call_result("sendMessage", {"chat_id": chat_id, "text": "Ссылка для подключения не найдена или уже использована. Вернитесь на сайт и отправьте заявку ещё раз."})
        return
    if conversation.chat_id and conversation.chat_id != chat_id:
        telegram_call_result("sendMessage", {"chat_id": chat_id, "text": "Эта ссылка уже привязана к другому Telegram-аккаунту."})
        return

    # Reuse an empty bot conversation if the customer had previously opened the bot.
    existing = TelegramConversation.objects.filter(chat_id=chat_id).exclude(pk=conversation.pk).first()
    if existing and existing.lead_id:
        telegram_call_result("sendMessage", {"chat_id": chat_id, "text": "Этот Telegram-аккаунт уже связан с другой заявкой. Продолжите общение с менеджером в существующем диалоге."})
        return

    lead_id = conversation.lead_id
    with transaction.atomic():
        if existing:
            for old_message in conversation.messages.all():
                old_message.conversation = existing
                old_message.save(update_fields=["conversation"])
            conversation.delete()
            conversation = existing

        lead = Lead.objects.get(pk=lead_id)
        if lead.status in (Lead.Status.DONE, Lead.Status.CANCELLED):
            stage = TelegramConversation.Stage.CLOSED
        else:
            stage = TelegramConversation.Stage.MANAGER
        conversation.chat_id = chat_id
        conversation.lead_id = lead_id
        conversation.telegram_link_token = None
        conversation.origin = TelegramConversation.Origin.WEBSITE
        conversation.name = conversation.name or lead.name
        conversation.phone = conversation.phone or lead.phone
        conversation.stage = stage
        conversation.save(update_fields=["chat_id", "telegram_link_token", "lead", "origin", "name", "phone", "stage", "updated_at"])
        TelegramMessage.objects.create(
            conversation=conversation,
            direction=TelegramMessage.Direction.IN,
            text="Клиент подключил Telegram к заявке с сайта.",
        )

    notify_managers_about_message(conversation, "Клиент подключил этот Telegram-чат к заявке с сайта.")
    reply = f"Готово! Telegram подключён к заявке #{conversation.lead_id}. Теперь менеджер может ответить вам в этом чате."
    send_to_conversation(conversation, reply)


def process_update(update):
    update_id = update.get("update_id")
    receipt = _claim_update(update_id) if update_id is not None else None
    if update_id is not None and receipt is None:
        existing = TelegramUpdateReceipt.objects.filter(update_id=update_id).first()
        if existing and existing.status == TelegramUpdateReceipt.Status.PROCESSING and existing.attempt_count < MAX_UPDATE_ATTEMPTS:
            raise TelegramUpdateInProgress(f"Update {update_id} is already processing.")
        return False
    if receipt:
        receipt.attempt_count += 1
        receipt.save(update_fields=["attempt_count", "updated_at"])

    try:
        _handle_update(update)
    except Exception as error:
        if receipt:
            receipt.status = TelegramUpdateReceipt.Status.FAILED
            receipt.error_code = type(error).__name__[:80]
            receipt.save(update_fields=["status", "error_code", "updated_at"])
        logger.exception("Telegram update %s failed (%s).", update_id or "unknown", type(error).__name__)
        raise
    if receipt:
        receipt.status = TelegramUpdateReceipt.Status.PROCESSED
        receipt.processed_at = timezone.now()
        receipt.error_code = ""
        receipt.save(update_fields=["status", "processed_at", "error_code", "updated_at"])
    return True


def _handle_update(update):
    message = update.get("message")
    if not message or not message.get("chat", {}).get("id"):
        return

    chat_id = str(message["chat"]["id"])
    text = (message.get("text") or "").strip()
    contact = message.get("contact") or {}
    photo_data = _download_telegram_photo(message.get("photo") or []) if message.get("photo") else None
    caption = (message.get("caption") or "").strip()
    user_id = str((message.get("from") or {}).get("id", ""))
    command = text.split(maxsplit=1)[0].split("@", 1)[0].lower() if text.startswith("/") else ""

    manager_account = ManagerTelegramAccount.objects.filter(chat_id=chat_id, is_active=True).first()
    if manager_account:
        if command == "/start":
            telegram_call_result("sendMessage", {"chat_id": chat_id, "text": "Аккаунт менеджера подключён к AutoBridge. Отвечайте клиентам в кабинете сайта."})
        elif command == "/help":
            telegram_call_result("sendMessage", {"chat_id": chat_id, "text": "Для работы с заявками откройте кабинет менеджера на сайте AutoBridge."})
        return

    if command == "/id":
        telegram_call_result("sendMessage", {"chat_id": chat_id, "text": f"Ваш Telegram chat ID: {chat_id}. Передайте его администратору AutoBridge для привязки аккаунта менеджера."})
        return

    if command == "/start" and len(text.split(maxsplit=1)) == 2:
        start_payload = text.split(maxsplit=1)[1].strip()
        if start_payload.startswith("connect_"):
            _connect_site_request(chat_id, start_payload.removeprefix("connect_"))
            return

    conversation, _ = TelegramConversation.objects.get_or_create(chat_id=chat_id)
    incoming_text = contact.get("phone_number") or text or caption or ("Фото от клиента" if message.get("photo") else "[неподдерживаемое сообщение]")
    incoming_record = TelegramMessage.objects.create(conversation=conversation, direction=TelegramMessage.Direction.IN, text=incoming_text)
    if photo_data:
        photo_content, photo_name = photo_data
        incoming_record.attachment.save(photo_name, ContentFile(photo_content), save=True)

    if command == "/help":
        send_to_conversation(conversation, "Я помогу передать заявку менеджеру. Напишите /start, чтобы начать, /cancel — чтобы отменить незавершённый запрос. Команда /id покажет Telegram chat ID для настройки аккаунта менеджера.")
        return

    if command == "/cancel":
        if conversation.stage in (TelegramConversation.Stage.NAME, TelegramConversation.Stage.PHONE, TelegramConversation.Stage.CANCELLED):
            conversation.name = ""
            conversation.phone = ""
            conversation.stage = TelegramConversation.Stage.CANCELLED
            conversation.save(update_fields=["name", "phone", "stage", "updated_at"])
            send_to_conversation(conversation, "Сбор данных отменён. Чтобы обратиться снова, отправьте /start.", {"remove_keyboard": True})
        elif conversation.stage == TelegramConversation.Stage.CLOSED:
            send_to_conversation(conversation, "Этот диалог уже завершён. Для нового обращения отправьте /start.")
        else:
            send_to_conversation(conversation, "Заявка уже передана менеджеру. Напишите ему в этом чате, чтобы обсудить отмену.")
        return

    if command == "/start":
        if conversation.stage in (TelegramConversation.Stage.WAITING, TelegramConversation.Stage.MANAGER) and conversation.lead_id:
            response = "Заявка принята, менеджер скоро подключится." if conversation.stage == TelegramConversation.Stage.WAITING else "Менеджер уже подключился. Напишите ваш вопрос в чат."
            send_to_conversation(conversation, response)
            return
        if conversation.stage == TelegramConversation.Stage.CLOSED and conversation.lead_id:
            conversation.lead = None
        conversation.name = ""
        conversation.phone = ""
        conversation.stage = TelegramConversation.Stage.NAME
        conversation.notification_error = ""
        conversation.save()
        send_to_conversation(conversation, "Здравствуйте! Я помощник AutoBridge. Как к вам обращаться?")
        return

    if conversation.stage == TelegramConversation.Stage.NAME:
        if len(text) < 2 or text.startswith("/"):
            send_to_conversation(conversation, "Напишите, пожалуйста, ваше имя. Для подсказки отправьте /help, для отмены — /cancel.")
            return
        conversation.name = text[:120]
        conversation.stage = TelegramConversation.Stage.PHONE
        conversation.save(update_fields=["name", "stage", "updated_at"])
        keyboard = {"keyboard": [[{"text": "Отправить мой номер", "request_contact": True}]], "resize_keyboard": True, "one_time_keyboard": True}
        send_to_conversation(conversation, "Укажите номер телефона или нажмите кнопку, чтобы отправить контакт.", keyboard)
    elif conversation.stage == TelegramConversation.Stage.PHONE:
        if contact and contact.get("user_id") and str(contact["user_id"]) != user_id:
            send_to_conversation(conversation, "Отправьте, пожалуйста, свой номер или введите его вручную.")
            return
        phone = (contact.get("phone_number") or text).strip()
        if sum(ch.isdigit() for ch in phone) < 7 or phone.startswith("/"):
            send_to_conversation(conversation, "Не получилось распознать номер. Введите телефон, например +375 29 123-45-67.")
            return
        conversation.phone = phone[:40]
        conversation.stage = TelegramConversation.Stage.WAITING
        lead = Lead.objects.create(name=conversation.name or "Клиент Telegram", phone=conversation.phone, message="Заявка через Telegram-бота")
        LeadStatusHistory.objects.create(lead=lead, new_status=lead.status)
        conversation.lead = lead
        conversation.save(update_fields=["phone", "stage", "lead", "notification_error", "updated_at"])
        send_to_conversation(conversation, "Спасибо! Заявка принята. Менеджер свяжется с вами в ближайшее рабочее время. Напишите сюда, если хотите дополнить обращение.", {"remove_keyboard": True})
        notify_managers(lead)
    elif conversation.stage == TelegramConversation.Stage.WAITING:
        notify_managers_about_message(conversation, f"{incoming_text}{' (фото прикреплено)' if photo_data else ''}")
    elif conversation.stage == TelegramConversation.Stage.MANAGER:
        notify_managers_about_message(conversation, f"{incoming_text}{' (фото прикреплено)' if photo_data else ''}")
    elif conversation.stage in (TelegramConversation.Stage.CANCELLED, TelegramConversation.Stage.CLOSED):
        send_to_conversation(conversation, "Чтобы начать новое обращение, отправьте /start. Для помощи — /help.")
