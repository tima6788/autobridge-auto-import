import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("catalog", "0006_remove_other_engine_type")]
    operations = [
        migrations.CreateModel(
            name="VehicleCostRule",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(max_length=120, verbose_name="Название правила")),
                ("engine_type", models.CharField(choices=[("gasoline", "Бензин"), ("diesel", "Дизель"), ("hybrid", "Гибрид"), ("electric", "Электро")], max_length=20, verbose_name="Тип двигателя")),
                ("year_from", models.PositiveSmallIntegerField(verbose_name="Год от")),
                ("year_to", models.PositiveSmallIntegerField(verbose_name="Год до")),
                ("volume_from_l", models.DecimalField(blank=True, decimal_places=1, max_digits=3, null=True, verbose_name="Объём от, л")),
                ("volume_to_l", models.DecimalField(blank=True, decimal_places=1, max_digits=3, null=True, verbose_name="Объём до, л")),
                ("base_fee_usd", models.DecimalField(decimal_places=2, default=0, max_digits=10, verbose_name="Базовый сбор, USD")),
                ("fee_per_liter_usd", models.DecimalField(decimal_places=2, default=0, max_digits=10, verbose_name="Сбор за литр объёма, USD")),
                ("priority", models.PositiveSmallIntegerField(default=0, verbose_name="Приоритет")),
                ("is_active", models.BooleanField(default=True, verbose_name="Активно")),
            ],
            options={"verbose_name": "правило расходов по автомобилю", "verbose_name_plural": "правила расходов по автомобилю", "ordering": ["-priority", "year_from", "name"]},
        ),
        migrations.AddField(
            model_name="costestimate",
            name="vehicle_specific_fee_usd",
            field=models.DecimalField(decimal_places=2, default=0, max_digits=10, verbose_name="Сбор по параметрам авто, USD"),
        ),
        migrations.AddField(
            model_name="costestimate",
            name="cost_rule_label",
            field=models.CharField(blank=True, max_length=120, verbose_name="Применённое правило"),
        ),
    ]
