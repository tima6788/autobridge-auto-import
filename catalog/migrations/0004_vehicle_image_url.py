from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("catalog", "0003_telegram_conversations")]
    operations = [
        migrations.AddField(
            model_name="vehicle",
            name="image_url",
            field=models.URLField(blank=True, verbose_name="Фото автомобиля"),
        ),
    ]
