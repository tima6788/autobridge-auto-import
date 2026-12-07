from django.db import migrations, models


ENGINE_CHOICES = [
    ("gasoline", "Бензин"),
    ("diesel", "Дизель"),
    ("hybrid", "Гибрид"),
    ("electric", "Электро"),
]


class Migration(migrations.Migration):
    dependencies = [("catalog", "0005_estimate_engine_details")]
    operations = [
        migrations.AlterField(
            model_name="vehicle",
            name="engine_type",
            field=models.CharField(blank=True, choices=ENGINE_CHOICES, max_length=20, verbose_name="Тип двигателя"),
        ),
        migrations.AlterField(
            model_name="costestimate",
            name="engine_type",
            field=models.CharField(choices=ENGINE_CHOICES, default="gasoline", max_length=20, verbose_name="Тип двигателя"),
        ),
    ]
