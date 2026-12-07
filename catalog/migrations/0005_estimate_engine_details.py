from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("catalog", "0004_vehicle_image_url")]
    operations = [
        migrations.AddField(
            model_name="vehicle",
            name="engine_type",
            field=models.CharField(blank=True, choices=[("gasoline", "Бензин"), ("diesel", "Дизель"), ("hybrid", "Гибрид"), ("electric", "Электро"), ("other", "Другое")], max_length=20, verbose_name="Тип двигателя"),
        ),
        migrations.AddField(
            model_name="vehicle",
            name="engine_volume_l",
            field=models.DecimalField(blank=True, decimal_places=1, max_digits=3, null=True, verbose_name="Объём двигателя, л"),
        ),
        migrations.AddField(
            model_name="costestimate",
            name="vehicle_year",
            field=models.PositiveSmallIntegerField(blank=True, null=True, verbose_name="Год автомобиля"),
        ),
        migrations.AddField(
            model_name="costestimate",
            name="engine_type",
            field=models.CharField(choices=[("gasoline", "Бензин"), ("diesel", "Дизель"), ("hybrid", "Гибрид"), ("electric", "Электро"), ("other", "Другое")], default="gasoline", max_length=20, verbose_name="Тип двигателя"),
        ),
        migrations.AddField(
            model_name="costestimate",
            name="engine_volume_l",
            field=models.DecimalField(blank=True, decimal_places=1, max_digits=3, null=True, verbose_name="Объём двигателя, л"),
        ),
    ]
