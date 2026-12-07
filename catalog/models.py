from django.conf import settings
from django.db import models
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator


def validate_vehicle_image_size(image):
    if image.size > 10 * 1024 * 1024:
        raise ValidationError("Размер изображения не должен превышать 10 МБ.")


class CustomerProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="customer_profile")
    phone = models.CharField("Телефон", max_length=40, blank=True)
    telegram_chat_id = models.CharField("Telegram chat ID", max_length=80, blank=True)
    password_reset_nonce = models.CharField("Версия ссылок сброса пароля", max_length=64, blank=True)

    class Meta:
        verbose_name = "профиль клиента"
        verbose_name_plural = "профили клиентов"

    def __str__(self):
        return self.user.email or self.user.username


class PasswordRecoveryRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Ожидает менеджера"
        ISSUED = "issued", "Ссылка создана"
        COMPLETED = "completed", "Завершён"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="password_recovery_requests")
    status = models.CharField("Статус", max_length=12, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField("Создан", auto_now_add=True)
    issued_at = models.DateTimeField("Ссылка создана", null=True, blank=True)
    completed_at = models.DateTimeField("Завершён", null=True, blank=True)
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="issued_password_recovery_links",
        verbose_name="Ссылку создал",
    )

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "запрос на восстановление пароля"
        verbose_name_plural = "запросы на восстановление пароля"

    def __str__(self):
        return f"Восстановление пароля #{self.pk} — {self.user.email or self.user.username}"


class Vehicle(models.Model):
    class Status(models.TextChoices):
        UPCOMING = "upcoming", "Ожидает аукциона"
        LIVE = "live", "На торгах"
        SOLD = "sold", "Продан"
        UNAVAILABLE = "unavailable", "Недоступен"

    class EngineType(models.TextChoices):
        GASOLINE = "gasoline", "Бензин"
        DIESEL = "diesel", "Дизель"
        HYBRID = "hybrid", "Гибрид"
        ELECTRIC = "electric", "Электро"

    lot_number = models.CharField("Номер лота Copart", max_length=32, unique=True)
    vin = models.CharField("VIN", max_length=32, blank=True)
    year = models.PositiveSmallIntegerField("Год", null=True, blank=True)
    engine_type = models.CharField("Тип двигателя", max_length=20, choices=EngineType.choices, blank=True)
    engine_volume_l = models.DecimalField("Объём двигателя, л", max_digits=3, decimal_places=1, null=True, blank=True)
    make = models.CharField("Марка", max_length=100, blank=True)
    model = models.CharField("Модель", max_length=120, blank=True)
    odometer_miles = models.PositiveIntegerField("Пробег, мили", null=True, blank=True)
    primary_damage = models.CharField("Основное повреждение", max_length=200, blank=True)
    sale_date = models.DateTimeField("Дата аукциона", null=True, blank=True)
    sale_location = models.CharField("Площадка", max_length=160, blank=True)
    current_bid_usd = models.DecimalField("Текущая ставка, USD", max_digits=12, decimal_places=2, null=True, blank=True)
    status = models.CharField("Статус", max_length=20, choices=Status.choices, default=Status.UPCOMING)
    lot_url = models.URLField("Ссылка на лот", blank=True)
    image = models.ImageField(
        "Фото автомобиля",
        upload_to="vehicles/",
        blank=True,
        validators=[FileExtensionValidator(["jpg", "jpeg", "png", "webp"]), validate_vehicle_image_size],
        help_text="JPG, PNG или WebP, до 10 МБ. Можно оставить пустым — будет показан плейсхолдер.",
    )
    image_url = models.URLField("Внешняя ссылка на фото", blank=True)
    imported_at = models.DateTimeField("Последний импорт", auto_now=True)

    class Meta:
        ordering = ["-sale_date", "lot_number"]
        verbose_name = "автомобиль"
        verbose_name_plural = "автомобили"

    def __str__(self):
        title = " ".join(part for part in (str(self.year or ""), self.make, self.model) if part)
        return f"{self.lot_number} — {title}" if title else self.lot_number


class CopartImportRun(models.Model):
    started_at = models.DateTimeField("Начало импорта", auto_now_add=True)
    filename = models.CharField("Имя файла", max_length=255)
    total_rows = models.PositiveIntegerField("Строк обработано", default=0)
    created_count = models.PositiveIntegerField("Создано", default=0)
    updated_count = models.PositiveIntegerField("Обновлено", default=0)
    skipped_count = models.PositiveIntegerField("Пропущено", default=0)
    errors = models.JSONField("Ошибки", default=list, blank=True)

    class Meta:
        ordering = ["-started_at"]
        verbose_name = "импорт Copart"
        verbose_name_plural = "журнал импорта Copart"

    def __str__(self):
        return f"{self.filename} — {self.started_at:%Y-%m-%d %H:%M}"


class CostSettings(models.Model):
    usd_byn_rate = models.DecimalField("Резервный курс USD/BYN", max_digits=10, decimal_places=4, default=3.0149)
    eur_byn_rate = models.DecimalField("Резервный курс EUR/BYN", max_digits=10, decimal_places=4, default=3.2867)
    fallback_rate_date = models.DateField("Дата резервных курсов", default="2026-12-01")
    telegram_url = models.URLField("Ссылка Telegram (замените на профиль)", default="https://t.me/", blank=True)
    instagram_url = models.URLField("Ссылка Instagram (замените на профиль)", default="https://www.instagram.com/", blank=True)
    auction_fee_usd = models.DecimalField("Аукционный сбор, USD", max_digits=10, decimal_places=2, default=800)
    us_delivery_usd = models.DecimalField("Доставка по США, USD", max_digits=10, decimal_places=2, default=1325)
    ocean_delivery_usd = models.DecimalField("Морская перевозка, USD", max_digits=10, decimal_places=2, default=2350)
    europe_minsk_usd = models.DecimalField("Европа — Минск, USD", max_digits=10, decimal_places=2, default=950)
    logistics_reserve_percent = models.DecimalField("Резерв логистики, %", max_digits=5, decimal_places=2, default=7.5)
    customs_clearance_byn = models.DecimalField("Таможенное оформление, BYN", max_digits=10, decimal_places=2, default=120)
    recycling_upto3_byn = models.DecimalField("Утильсбор ДВС до 3 лет, BYN", max_digits=10, decimal_places=2, default=624.92)
    recycling_over3_byn = models.DecimalField("Утильсбор ДВС старше 3 лет, BYN", max_digits=10, decimal_places=2, default=1282.02)
    recycling_ev_upto3_byn = models.DecimalField("Утильсбор электромобиля до 3 лет, BYN", max_digits=10, decimal_places=2, default=1229.28)
    recycling_ev_over3_byn = models.DecimalField("Утильсбор электромобиля старше 3 лет, BYN", max_digits=10, decimal_places=2, default=2950.38)
    ev_quota_available = models.BooleanField("Квота на электромобили доступна", default=False)
    ev_duty_percent = models.DecimalField("Пошлина на электромобиль при исчерпанной квоте, %", max_digits=5, decimal_places=2, default=15)
    ev_vat_percent_over5 = models.DecimalField("НДС электромобиля старше 5 лет, %", max_digits=5, decimal_places=2, default=20)
    updated_at = models.DateTimeField("Обновлено", auto_now=True)

    class Meta:
        verbose_name = "тариф калькулятора"
        verbose_name_plural = "тарифы калькулятора"

    def __str__(self):
        return f"Тарифы (USD/BYN {self.usd_byn_rate})"

    @classmethod
    def current(cls):
        return cls.objects.first() or cls.objects.create()



class CostEstimate(models.Model):
    class EngineType(models.TextChoices):
        GASOLINE = "gasoline", "Бензин"
        DIESEL = "diesel", "Дизель"
        HYBRID = "hybrid", "Гибрид"
        ELECTRIC = "electric", "Электро"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="cost_estimates")
    vehicle = models.ForeignKey(Vehicle, on_delete=models.SET_NULL, null=True, blank=True, related_name="estimates")
    vehicle_year = models.PositiveSmallIntegerField("Год автомобиля", null=True, blank=True)
    engine_type = models.CharField("Тип двигателя", max_length=20, choices=EngineType.choices, default=EngineType.GASOLINE)
    engine_volume_l = models.DecimalField("Объём двигателя, л", max_digits=3, decimal_places=1, null=True, blank=True)
    production_month = models.PositiveSmallIntegerField("Месяц выпуска", default=1)
    engine_volume_cc = models.PositiveIntegerField("Объём двигателя, см³", default=0)
    us_state_port = models.CharField("Штат/порт отправки", max_length=100, blank=True)
    vehicle_price_usd = models.DecimalField("Цена авто, USD", max_digits=12, decimal_places=2)
    auction_fee_usd = models.DecimalField("Аукционный сбор, USD", max_digits=10, decimal_places=2)
    us_delivery_usd = models.DecimalField("Доставка по США, USD", max_digits=10, decimal_places=2)
    ocean_delivery_usd = models.DecimalField("Морская перевозка, USD", max_digits=10, decimal_places=2)
    other_costs_usd = models.DecimalField("Прочие расходы, USD", max_digits=10, decimal_places=2)
    usd_byn_rate = models.DecimalField("Курс USD/BYN", max_digits=10, decimal_places=4)
    total_usd = models.DecimalField("Итого, USD", max_digits=12, decimal_places=2)
    total_byn = models.DecimalField("Итого, BYN", max_digits=14, decimal_places=2)
    eur_byn_rate = models.DecimalField("Курс EUR/BYN", max_digits=10, decimal_places=4, default=3.45)
    exchange_rate_date = models.DateField("Дата курса", null=True, blank=True)
    customs_value_eur = models.DecimalField("Таможенная стоимость, EUR", max_digits=14, decimal_places=2, default=0)
    customs_duty_eur = models.DecimalField("Таможенный платёж, EUR", max_digits=14, decimal_places=2, default=0)
    ev_vat_eur = models.DecimalField("НДС электромобиля, EUR", max_digits=14, decimal_places=2, default=0)
    europe_minsk_usd = models.DecimalField("Европа — Минск, USD", max_digits=10, decimal_places=2, default=950)
    logistics_reserve_usd = models.DecimalField("Резерв логистики, USD", max_digits=10, decimal_places=2, default=0)
    customs_clearance_byn = models.DecimalField("Таможенное оформление, BYN", max_digits=10, decimal_places=2, default=120)
    recycling_fee_byn = models.DecimalField("Утильсбор, BYN", max_digits=10, decimal_places=2, default=0)
    age_months = models.PositiveSmallIntegerField("Возраст на дату расчёта, месяцев", default=0)
    calculation_details = models.JSONField("Состав расчёта", default=dict, blank=True)
    created_at = models.DateTimeField("Дата расчёта", auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "расчёт стоимости"
        verbose_name_plural = "расчёты стоимости"

    def __str__(self):
        return f"Расчёт {self.pk}: {self.total_usd} USD"


class Lead(models.Model):
    class ContactMethod(models.TextChoices):
        PHONE = "phone", "Телефон"
        TELEGRAM = "telegram", "Telegram username"

    class Status(models.TextChoices):
        NEW = "new", "Новая"
        CONTACT = "contact", "Связаться с клиентом"
        IN_PROGRESS = "in_progress", "В работе"
        DONE = "done", "Завершена"
        CANCELLED = "cancelled", "Отменена"

    class TrackingStatus(models.TextChoices):
        AUCTION = "auction", "На аукционе"
        PURCHASED = "purchased", "Выкуплена"
        US_PORT = "us_port", "В порту США"
        SAILING = "sailing", "Плывёт в Латвию"
        LATVIA_PORT = "latvia_port", "В порту Латвии"
        BELARUS_BORDER = "belarus_border", "На границе РБ"
        READY = "ready", "Можете забирать авто! Ура!"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="leads")
    vehicle = models.ForeignKey(Vehicle, on_delete=models.SET_NULL, null=True, blank=True, related_name="leads")
    estimate = models.ForeignKey(CostEstimate, on_delete=models.SET_NULL, null=True, blank=True, related_name="leads")
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="managed_leads")
    name = models.CharField("Имя", max_length=120)
    email = models.EmailField("Email", blank=True)
    contact_method = models.CharField("Предпочтительный способ связи", max_length=12, choices=ContactMethod.choices, default=ContactMethod.PHONE)
    phone = models.CharField("Телефон", max_length=40, blank=True)
    telegram_username = models.CharField("Telegram username", max_length=33, blank=True)
    message = models.TextField("Комментарий", blank=True)
    status = models.CharField("Статус", max_length=20, choices=Status.choices, default=Status.NEW)
    tracking_status = models.CharField("Статус отслеживания автомобиля", max_length=24, choices=TrackingStatus.choices, default=TrackingStatus.AUCTION)
    telegram_notification_error = models.CharField("Ошибка уведомления в Telegram", max_length=255, blank=True)
    created_at = models.DateTimeField("Создана", auto_now_add=True)
    updated_at = models.DateTimeField("Обновлена", auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "заявка"
        verbose_name_plural = "заявки"

    def __str__(self):
        return f"Заявка #{self.pk} — {self.name}"


class LeadStatusHistory(models.Model):
    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name="status_history")
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    old_status = models.CharField("Предыдущий статус", max_length=20, blank=True)
    new_status = models.CharField("Новый статус", max_length=20, choices=Lead.Status.choices)
    changed_at = models.DateTimeField("Дата изменения", auto_now_add=True)

    class Meta:
        ordering = ["-changed_at"]
        verbose_name = "изменение статуса заявки"
        verbose_name_plural = "история статусов заявок"


class TelegramConversation(models.Model):
    class Origin(models.TextChoices):
        TELEGRAM = "telegram", "Telegram"
        WEBSITE = "website", "Сайт"
    class Stage(models.TextChoices):
        NAME = "name", "Ожидает имя"
        PHONE = "phone", "Ожидает телефон"
        WAITING = "waiting", "Ожидает менеджера"
        MANAGER = "manager", "Менеджер подключился"
        CANCELLED = "cancelled", "Сбор данных отменён"
        CLOSED = "closed", "Диалог завершён"

    chat_id = models.CharField("Telegram chat ID", max_length=80, unique=True, null=True, blank=True)
    telegram_link_token = models.CharField("Одноразовый токен привязки Telegram", max_length=64, unique=True, null=True, blank=True)
    origin = models.CharField("Источник обращения", max_length=12, choices=Origin.choices, default=Origin.TELEGRAM)
    name = models.CharField("Имя клиента", max_length=120, blank=True)
    phone = models.CharField("Телефон", max_length=40, blank=True)
    stage = models.CharField("Этап", max_length=20, choices=Stage.choices, default=Stage.NAME)
    lead = models.OneToOneField(Lead, on_delete=models.SET_NULL, null=True, blank=True, related_name="telegram_conversation")
    is_archived = models.BooleanField("В архиве", default=False)
    notification_error = models.CharField("Ошибка уведомления менеджера", max_length=255, blank=True)
    updated_at = models.DateTimeField("Последнее сообщение", auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        verbose_name = "диалог Telegram"
        verbose_name_plural = "диалоги Telegram"

    def __str__(self):
        return f"Telegram {self.chat_id} — {self.name or 'новый клиент'}"


class TelegramMessage(models.Model):
    class Direction(models.TextChoices):
        IN = "in", "От клиента"
        OUT = "out", "От автосалона"

    class DeliveryStatus(models.TextChoices):
        SENT = "sent", "Отправлено"
        FAILED = "failed", "Ошибка отправки"

    conversation = models.ForeignKey(TelegramConversation, on_delete=models.CASCADE, related_name="messages")
    direction = models.CharField("Направление", max_length=3, choices=Direction.choices)
    text = models.TextField("Сообщение")
    attachment = models.FileField("Фото", upload_to="telegram_messages/%Y/%m/", blank=True)
    delivery_status = models.CharField("Статус доставки", max_length=10, choices=DeliveryStatus.choices, default=DeliveryStatus.SENT)
    delivery_error = models.CharField("Ошибка доставки", max_length=255, blank=True)
    created_at = models.DateTimeField("Дата", auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        verbose_name = "сообщение Telegram"
        verbose_name_plural = "сообщения Telegram"


class ManagerTelegramAccount(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="telegram_account", verbose_name="Менеджер")
    chat_id = models.CharField("Telegram chat ID", max_length=80, unique=True)
    is_active = models.BooleanField("Активна", default=True)
    created_at = models.DateTimeField("Создана", auto_now_add=True)

    class Meta:
        verbose_name = "Telegram-привязка менеджера"
        verbose_name_plural = "Telegram-привязки менеджеров"

    def __str__(self):
        return f"{self.user} — {self.chat_id}"

    def clean(self):
        super().clean()
        if self.user_id and not (self.user.is_staff or self.user.groups.filter(name="manager").exists()):
            raise ValidationError({"user": "Telegram chat ID можно привязать только к аккаунту менеджера."})

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.is_active:
            stale_link_error = "не настроен Telegram chat ID"
            Lead.objects.filter(
                assigned_to_id=self.user_id,
                telegram_notification_error__icontains=stale_link_error,
            ).update(telegram_notification_error="")
            TelegramConversation.objects.filter(
                lead__assigned_to_id=self.user_id,
                notification_error__icontains=stale_link_error,
            ).update(notification_error="")


class TelegramUpdateReceipt(models.Model):
    class Status(models.TextChoices):
        PROCESSING = "processing", "Обрабатывается"
        PROCESSED = "processed", "Обработано"
        FAILED = "failed", "Ошибка обработки"

    update_id = models.BigIntegerField("Telegram update ID", unique=True)
    status = models.CharField("Статус", max_length=12, choices=Status.choices, default=Status.PROCESSING)
    attempt_count = models.PositiveSmallIntegerField("Попыток обработки", default=0)
    error_code = models.CharField("Код ошибки", max_length=80, blank=True)
    created_at = models.DateTimeField("Создан", auto_now_add=True)
    updated_at = models.DateTimeField("Обновлён", auto_now=True)
    processed_at = models.DateTimeField("Обработан", null=True, blank=True)

    class Meta:
        verbose_name = "обработанное обновление Telegram"
        verbose_name_plural = "обработанные обновления Telegram"

    def __str__(self):
        return f"Update {self.update_id} — {self.get_status_display()}"
