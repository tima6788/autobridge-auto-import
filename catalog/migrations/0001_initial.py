from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = [
        migrations.CreateModel(
            name="CopartImportRun",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("started_at", models.DateTimeField(auto_now_add=True, verbose_name="Начало импорта")),
                ("filename", models.CharField(max_length=255, verbose_name="Имя файла")),
                ("total_rows", models.PositiveIntegerField(default=0, verbose_name="Строк обработано")),
                ("created_count", models.PositiveIntegerField(default=0, verbose_name="Создано")),
                ("updated_count", models.PositiveIntegerField(default=0, verbose_name="Обновлено")),
                ("skipped_count", models.PositiveIntegerField(default=0, verbose_name="Пропущено")),
                ("errors", models.JSONField(blank=True, default=list, verbose_name="Ошибки")),
            ],
            options={"verbose_name": "импорт Copart", "verbose_name_plural": "журнал импорта Copart", "ordering": ["-started_at"]},
        ),
        migrations.CreateModel(
            name="Vehicle",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("lot_number", models.CharField(max_length=32, unique=True, verbose_name="Номер лота Copart")),
                ("vin", models.CharField(blank=True, max_length=32, verbose_name="VIN")),
                ("year", models.PositiveSmallIntegerField(blank=True, null=True, verbose_name="Год")),
                ("make", models.CharField(blank=True, max_length=100, verbose_name="Марка")),
                ("model", models.CharField(blank=True, max_length=120, verbose_name="Модель")),
                ("odometer_miles", models.PositiveIntegerField(blank=True, null=True, verbose_name="Пробег, мили")),
                ("primary_damage", models.CharField(blank=True, max_length=200, verbose_name="Основное повреждение")),
                ("sale_date", models.DateTimeField(blank=True, null=True, verbose_name="Дата аукциона")),
                ("sale_location", models.CharField(blank=True, max_length=160, verbose_name="Площадка")),
                ("current_bid_usd", models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True, verbose_name="Текущая ставка, USD")),
                ("status", models.CharField(choices=[("upcoming", "Ожидает аукциона"), ("live", "На торгах"), ("sold", "Продан"), ("unavailable", "Недоступен")], default="upcoming", max_length=20, verbose_name="Статус")),
                ("lot_url", models.URLField(blank=True, verbose_name="Ссылка на лот")),
                ("imported_at", models.DateTimeField(auto_now=True, verbose_name="Последний импорт")),
            ],
            options={"verbose_name": "автомобиль", "verbose_name_plural": "автомобили", "ordering": ["-sale_date", "lot_number"]},
        ),
    ]
