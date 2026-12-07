from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import (
    Lead,
    LeadStatusHistory,
    ManagerTelegramAccount,
    TelegramConversation,
    TelegramMessage,
    TelegramUpdateReceipt,
)
from .telegram_bot import notify_managers_about_message, process_update, send_to_conversation


@override_settings(TELEGRAM_MANAGER_CHAT_IDS=["legacy-manager-chat"])
class TelegramBotTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="client", password="pw")
        self.chat_id = "customer-chat"

    def update(self, update_id, text=None, contact=None):
        message = {"chat": {"id": self.chat_id}, "from": {"id": 101}}
        if text is not None:
            message["text"] = text
        if contact is not None:
            message["contact"] = contact
        return {"update_id": update_id, "message": message}

    @patch("catalog.telegram_bot.telegram_call_result", return_value=(True, ""))
    def test_start_does_not_reset_an_active_request(self, send):
        lead = Lead.objects.create(name="Клиент", phone="+375291234567")
        conversation = TelegramConversation.objects.create(
            chat_id=self.chat_id,
            name=lead.name,
            phone=lead.phone,
            stage=TelegramConversation.Stage.WAITING,
            lead=lead,
        )

        process_update(self.update(1, "/start"))

        conversation.refresh_from_db()
        self.assertEqual(conversation.lead_id, lead.pk)
        self.assertEqual(conversation.stage, TelegramConversation.Stage.WAITING)
        self.assertEqual(conversation.name, "Клиент")
        self.assertEqual(Lead.objects.count(), 1)
        self.assertIn("Заявка принята", TelegramMessage.objects.filter(direction="out").latest("pk").text)

    @patch("catalog.telegram_bot.telegram_call_result", return_value=(True, ""))
    def test_cancel_and_restart_draft(self, send):
        process_update(self.update(1, "/start"))
        process_update(self.update(2, "Мария"))
        process_update(self.update(3, "/cancel"))
        conversation = TelegramConversation.objects.get(chat_id=self.chat_id)
        self.assertEqual(conversation.stage, TelegramConversation.Stage.CANCELLED)
        self.assertEqual(Lead.objects.count(), 0)

        process_update(self.update(4, "/start"))
        conversation.refresh_from_db()
        self.assertEqual(conversation.stage, TelegramConversation.Stage.NAME)

    @patch("catalog.telegram_bot.telegram_call_result", return_value=(True, ""))
    def test_help_is_available_before_collecting_name(self, send):
        process_update(self.update(1, "/help"))
        self.assertEqual(Lead.objects.count(), 0)
        self.assertIn("/cancel", TelegramMessage.objects.filter(direction="out").latest("pk").text)

    @patch("catalog.telegram_bot.telegram_call_result", return_value=(True, ""))
    def test_duplicate_update_is_processed_once(self, send):
        update = self.update(55, "/start")
        process_update(update)
        message_count = TelegramMessage.objects.count()
        self.assertFalse(process_update(update))
        self.assertEqual(TelegramMessage.objects.count(), message_count)
        self.assertEqual(TelegramUpdateReceipt.objects.get(update_id=55).status, TelegramUpdateReceipt.Status.PROCESSED)

    @patch("catalog.telegram_bot.telegram_call_result", return_value=(True, ""))
    def test_contact_from_another_telegram_user_is_rejected(self, send):
        process_update(self.update(1, "/start"))
        process_update(self.update(2, "Пётр"))
        process_update(self.update(3, contact={"phone_number": "+375291234567", "user_id": 202}))
        self.assertEqual(Lead.objects.count(), 0)
        self.assertEqual(TelegramConversation.objects.get(chat_id=self.chat_id).stage, TelegramConversation.Stage.PHONE)

    @patch("catalog.telegram_bot.telegram_call_result", return_value=(True, ""))
    def test_assigned_client_messages_only_notify_assigned_manager(self, send):
        group = Group.objects.create(name="manager")
        assigned = get_user_model().objects.create_user(username="assigned", password="pw")
        assigned.groups.add(group)
        assigned_account = ManagerTelegramAccount.objects.create(user=assigned, chat_id="assigned-chat")
        lead = Lead.objects.create(name="Клиент", phone="+375291234567", assigned_to=assigned)
        conversation = TelegramConversation.objects.create(chat_id=self.chat_id, lead=lead)

        notify_managers_about_message(conversation, "Интересует автомобиль")

        send.assert_called_once()
        self.assertEqual(send.call_args.args[1]["chat_id"], assigned_account.chat_id)
        self.assertEqual(conversation.notification_error, "")

    def test_manager_link_clears_only_stale_missing_id_warnings(self):
        manager = get_user_model().objects.create_user(username="linked-manager", password="pw", is_staff=True)
        stale_lead = Lead.objects.create(
            name="Клиент 1",
            phone="+375291234567",
            assigned_to=manager,
            telegram_notification_error="У назначенного менеджера не настроен Telegram chat ID.",
        )
        stale_conversation = TelegramConversation.objects.create(
            chat_id="stale-chat",
            lead=stale_lead,
            notification_error="У ответственного менеджера не настроен Telegram chat ID.",
        )
        actual_failure_lead = Lead.objects.create(
            name="Клиент 2",
            phone="+375291234568",
            assigned_to=manager,
            telegram_notification_error="Не доставлено уведомление (http_403).",
        )
        actual_failure_conversation = TelegramConversation.objects.create(
            chat_id="failed-chat",
            lead=actual_failure_lead,
            notification_error="Не доставлено уведомление (http_403).",
        )

        ManagerTelegramAccount.objects.create(user=manager, chat_id="manager-chat")

        stale_lead.refresh_from_db()
        stale_conversation.refresh_from_db()
        actual_failure_lead.refresh_from_db()
        actual_failure_conversation.refresh_from_db()
        self.assertEqual(stale_lead.telegram_notification_error, "")
        self.assertEqual(stale_conversation.notification_error, "")
        self.assertIn("http_403", actual_failure_lead.telegram_notification_error)
        self.assertIn("http_403", actual_failure_conversation.notification_error)

    @patch("catalog.telegram_bot.telegram_call_result", return_value=(False, "http_403"))
    def test_failed_outgoing_message_is_saved_for_manager(self, send):
        conversation = TelegramConversation.objects.create(chat_id=self.chat_id)

        self.assertFalse(send_to_conversation(conversation, "Проверка доставки"))

        saved = TelegramMessage.objects.get(conversation=conversation)
        self.assertEqual(saved.delivery_status, TelegramMessage.DeliveryStatus.FAILED)
        self.assertEqual(saved.delivery_error, "http_403")

    def test_same_status_does_not_create_history(self):
        manager = get_user_model().objects.create_user(username="manager", password="pw")
        group = Group.objects.create(name="manager")
        manager.groups.add(group)
        lead = Lead.objects.create(name="Клиент", phone="+375291234567", assigned_to=manager)
        self.client.force_login(manager)

        response = self.client.post(reverse("update_lead_status", args=[lead.pk]), {"status": Lead.Status.NEW})

        self.assertEqual(response.status_code, 302)
        self.assertEqual(LeadStatusHistory.objects.filter(lead=lead).count(), 0)

    @patch("catalog.views.notify_assigned_manager", return_value=True)
    @patch("catalog.views.send_to_conversation", return_value=True)
    def test_connecting_manager_claims_lead_and_notifies_client_once(self, send_client, notify_manager):
        manager = get_user_model().objects.create_user(username="manager", password="pw")
        group = Group.objects.create(name="manager")
        manager.groups.add(group)
        lead = Lead.objects.create(name="Клиент", phone="+375291234567")
        conversation = TelegramConversation.objects.create(chat_id=self.chat_id, lead=lead)
        self.client.force_login(manager)

        response = self.client.post(reverse("update_lead_status", args=[lead.pk]), {"status": Lead.Status.IN_PROGRESS})
        self.assertEqual(response.status_code, 302)
        lead.refresh_from_db()
        conversation.refresh_from_db()
        self.assertEqual(lead.assigned_to_id, manager.pk)
        self.assertEqual(conversation.stage, TelegramConversation.Stage.MANAGER)
        self.assertEqual(LeadStatusHistory.objects.filter(lead=lead).count(), 1)
        send_client.assert_called_once()
        notify_manager.assert_called_once_with(lead)

        self.client.post(reverse("update_lead_status", args=[lead.pk]), {"status": Lead.Status.IN_PROGRESS})
        self.assertEqual(LeadStatusHistory.objects.filter(lead=lead).count(), 1)
        send_client.assert_called_once()

    @patch("catalog.views.notify_assigned_manager", return_value=True)
    def test_staff_can_transfer_lead_to_another_manager(self, notify_manager):
        staff = get_user_model().objects.create_user(username="admin", password="pw", is_staff=True)
        group = Group.objects.create(name="manager")
        first = get_user_model().objects.create_user(username="first", password="pw")
        second = get_user_model().objects.create_user(username="second", password="pw")
        first.groups.add(group)
        second.groups.add(group)
        lead = Lead.objects.create(name="Клиент", phone="+375291234567", assigned_to=first)
        self.client.force_login(staff)

        response = self.client.post(reverse("assign_lead_manager", args=[lead.pk]), {"manager_id": second.pk})

        self.assertEqual(response.status_code, 302)
        lead.refresh_from_db()
        self.assertEqual(lead.assigned_to_id, second.pk)
        notify_manager.assert_called_once_with(lead)

    def test_manager_cannot_change_another_managers_lead(self):
        group = Group.objects.create(name="manager")
        owner = get_user_model().objects.create_user(username="owner", password="pw")
        stranger = get_user_model().objects.create_user(username="stranger", password="pw")
        owner.groups.add(group)
        stranger.groups.add(group)
        lead = Lead.objects.create(name="Клиент", phone="+375291234567", assigned_to=owner)
        self.client.force_login(stranger)

        response = self.client.post(reverse("update_lead_status", args=[lead.pk]), {"status": Lead.Status.DONE})

        self.assertEqual(response.status_code, 404)
        lead.refresh_from_db()
        self.assertEqual(lead.status, Lead.Status.NEW)

    def test_manager_dashboard_renders_assignment_and_delivery_details(self):
        staff = get_user_model().objects.create_user(username="admin", password="pw", is_staff=True)
        lead = Lead.objects.create(
            name="Клиент",
            phone="+375291234567",
            telegram_notification_error="Не доставлено уведомление (http_403).",
        )
        conversation = TelegramConversation.objects.create(chat_id=self.chat_id, lead=lead)
        TelegramMessage.objects.create(
            conversation=conversation,
            direction=TelegramMessage.Direction.OUT,
            text="Ответ",
            delivery_status=TelegramMessage.DeliveryStatus.FAILED,
            delivery_error="http_403",
        )
        self.client.force_login(staff)

        response = self.client.get(reverse("manager_dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Не доставлено уведомление")
        self.assertContains(response, "Не отправлено: http_403")
        self.assertContains(response, f"/manager/leads/{lead.pk}/assign/")
        self.assertContains(response, "manager_live_updates.js")
        self.assertContains(response, "data-telegram-live")
        self.assertContains(response, f"Заявка #{lead.pk} · Новая")
        self.assertContains(response, "class=\"status-form\"")
        self.assertNotContains(response, "conversation-status-form")
        self.assertNotContains(response, "Подключиться к диалогу")

    def test_manager_live_updates_returns_new_messages_without_page_reload(self):
        manager = get_user_model().objects.create_user(username="manager", password="pw")
        group = Group.objects.create(name="manager")
        manager.groups.add(group)
        lead = Lead.objects.create(name="Клиент", phone="+375291234567")
        conversation = TelegramConversation.objects.create(chat_id=self.chat_id, lead=lead)
        previous = TelegramMessage.objects.create(
            conversation=conversation,
            direction=TelegramMessage.Direction.IN,
            text="Исходное сообщение",
        )
        self.client.force_login(manager)

        empty_response = self.client.get(reverse("manager_telegram_updates"), {"after": previous.pk})
        self.assertEqual(empty_response.status_code, 200)
        self.assertEqual(empty_response.json()["conversations"], [])

        new_message = TelegramMessage.objects.create(
            conversation=conversation,
            direction=TelegramMessage.Direction.IN,
            text="Новое сообщение клиента",
        )
        response = self.client.get(reverse("manager_telegram_updates"), {"after": previous.pk})

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["cursor"], new_message.pk)
        self.assertEqual(payload["conversations"][0]["id"], conversation.pk)
        self.assertIn("Новое сообщение клиента", payload["conversations"][0]["html"])

    def test_manager_live_updates_rejects_invalid_cursor(self):
        staff = get_user_model().objects.create_user(username="admin", password="pw", is_staff=True)
        self.client.force_login(staff)

        response = self.client.get(reverse("manager_telegram_updates"), {"after": "invalid"})

        self.assertEqual(response.status_code, 400)

    @patch("catalog.views.send_to_conversation")
    def test_manager_can_reply_without_page_reload(self, send):
        staff = get_user_model().objects.create_user(username="admin", password="pw", is_staff=True)
        lead = Lead.objects.create(name="Клиент", phone="+375291234567", status=Lead.Status.IN_PROGRESS)
        conversation = TelegramConversation.objects.create(
            chat_id=self.chat_id,
            lead=lead,
            stage=TelegramConversation.Stage.MANAGER,
        )

        def persist_reply(current_conversation, text):
            TelegramMessage.objects.create(
                conversation=current_conversation,
                direction=TelegramMessage.Direction.OUT,
                text=text,
                delivery_status=TelegramMessage.DeliveryStatus.SENT,
            )
            return True

        send.side_effect = persist_reply
        self.client.force_login(staff)

        response = self.client.post(
            reverse("telegram_manager_reply", args=[conversation.pk]),
            {"text": "Ответ без перезагрузки"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/json")
        self.assertTrue(response.json()["ok"])
        self.assertIn("Ответ без перезагрузки", response.json()["html"])
        send.assert_called_once_with(conversation, "Ответ без перезагрузки")

    @patch("catalog.views.notify_assigned_manager", return_value=True)
    @patch("catalog.views.send_to_conversation", return_value=True)
    def test_manager_changes_status_from_lead_table(self, send_client, notify_manager):
        staff = get_user_model().objects.create_user(username="admin", password="pw", is_staff=True)
        lead = Lead.objects.create(name="Клиент", phone="+375291234567")
        conversation = TelegramConversation.objects.create(
            chat_id=self.chat_id,
            lead=lead,
            stage=TelegramConversation.Stage.WAITING,
        )
        self.client.force_login(staff)

        response = self.client.post(
            reverse("update_lead_status", args=[lead.pk]),
            {"status": Lead.Status.IN_PROGRESS},
        )

        self.assertEqual(response.status_code, 302)
        lead.refresh_from_db()
        conversation.refresh_from_db()
        self.assertEqual(lead.status, Lead.Status.IN_PROGRESS)
        self.assertEqual(conversation.stage, TelegramConversation.Stage.MANAGER)
        self.assertEqual(LeadStatusHistory.objects.filter(lead=lead).count(), 1)
        send_client.assert_called_once()
        notify_manager.assert_called_once_with(lead)


