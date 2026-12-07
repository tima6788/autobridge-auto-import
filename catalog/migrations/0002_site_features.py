import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name="CostSettings",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("usd_byn_rate", models.DecimalField(decimal_places=4, default=3.25, max_digits=10, verbose_name="Курс USD/BYN")),
                ("auction_fee_usd", models.DecimalField(decimal_places=2, default=650, max_digits=10, verbose_name="Аукционный сбор, USD")),
                ("us_delivery_usd", models.DecimalField(decimal_places=2, default=500, max_digits=10, verbose_name="Доставка по США, USD")),
                ("ocean_delivery_usd", models.DecimalField(decimal_places=2, default=1500, max_digits=10, verbose_name="Морская перевозка, USD")),
                ("other_costs_usd", models.DecimalField(decimal_places=2, default=500, max_digits=10, verbose_name="Прочие расходы, USD")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="Обновлено")),
            ],
            options={"verbose_name": "тариф калькулятора", "verbose_name_plural": "тарифы калькулятора"},
        ),
        migrations.CreateModel(
            name="CustomerProfile",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("phone", models.CharField(blank=True, max_length=40, verbose_name="Телефон")),
                ("telegram_chat_id", models.CharField(blank=True, max_length=80, verbose_name="Telegram chat ID")),
                ("user", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="customer_profile", to=settings.AUTH_USER_MODEL)),
            ],
            options={"verbose_name": "профиль клиента", "verbose_name_plural": "профили клиентов"},
        ),
        migrations.CreateModel(
            name="CostEstimate",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("vehicle_price_usd", models.DecimalField(decimal_places=2, max_digits=12, verbose_name="Цена авто, USD")),
                ("auction_fee_usd", models.DecimalField(decimal_places=2, max_digits=10, verbose_name="Аукционный сбор, USD")),
                ("us_delivery_usd", models.DecimalField(decimal_places=2, max_digits=10, verbose_name="Доставка по США, USD")),
                ("ocean_delivery_usd", models.DecimalField(decimal_places=2, max_digits=10, verbose_name="Морская перевозка, USD")),
                ("other_costs_usd", models.DecimalField(decimal_places=2, max_digits=10, verbose_name="Прочие расходы, USD")),
                ("usd_byn_rate", models.DecimalField(decimal_places=4, max_digits=10, verbose_name="Курс USD/BYN")),
                ("total_usd", models.DecimalField(decimal_places=2, max_digits=12, verbose_name="Итого, USD")),
                ("total_byn", models.DecimalField(decimal_places=2, max_digits=14, verbose_name="Итого, BYN")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="Дата расчёта")),
                ("user", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="cost_estimates", to=settings.AUTH_USER_MODEL)),
                ("vehicle", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="estimates", to="catalog.vehicle")),
            ],
            options={"verbose_name": "расчёт стоимости", "verbose_name_plural": "расчёты стоимости", "ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="Lead",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=120, verbose_name="Имя")),
                ("email", models.EmailField(max_length=254, verbose_name="Email")),
                ("phone", models.CharField(max_length=40, verbose_name="Телефон")),
                ("message", models.TextField(blank=True, verbose_name="Комментарий")),
                ("status", models.CharField(choices=[("new", "Новая"), ("contact", "Связаться с клиентом"), ("in_progress", "В работе"), ("done", "Завершена"), ("cancelled", "Отменена")], default="new", max_length=20, verbose_name="Статус")),
                ("created_at", models.DateTimeField(auto_now_add=True, verbose_name="Создана")),
                ("updated_at", models.DateTimeField(auto_now=True, verbose_name="Обновлена")),
                ("assigned_to", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="managed_leads", to=settings.AUTH_USER_MODEL)),
                ("estimate", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="leads", to="catalog.costestimate")),
                ("user", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="leads", to=settings.AUTH_USER_MODEL)),
                ("vehicle", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="leads", to="catalog.vehicle")),
            ],
            options={"verbose_name": "заявка", "verbose_name_plural": "заявки", "ordering": ["-created_at"]},
        ),
        migrations.CreateModel(
            name="LeadStatusHistory",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("old_status", models.CharField(blank=True, max_length=20, verbose_name="Предыдущий статус")),
                ("new_status", models.CharField(choices=[("new", "Новая"), ("contact", "Связаться с клиентом"), ("in_progress", "В работе"), ("done", "Завершена"), ("cancelled", "Отменена")], max_length=20, verbose_name="Новый статус")),
                ("changed_at", models.DateTimeField(auto_now_add=True, verbose_name="Дата изменения")),
                ("changed_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL)),
                ("lead", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="status_history", to="catalog.lead")),
            ],
            options={"verbose_name": "изменение статуса заявки", "verbose_name_plural": "история статусов заявок", "ordering": ["-changed_at"]},
        ),
    ]
