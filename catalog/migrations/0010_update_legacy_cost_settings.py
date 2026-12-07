from decimal import Decimal
from django.db import migrations

def update_legacy_defaults(apps, schema_editor):
    CostSettings = apps.get_model("catalog", "CostSettings")
    for item in CostSettings.objects.all():
        changes = {}
        for field, old, new in (("auction_fee_usd", Decimal("650"), Decimal("800")), ("us_delivery_usd", Decimal("500"), Decimal("1325")), ("ocean_delivery_usd", Decimal("1500"), Decimal("2350"))):
            if getattr(item, field) == old:
                changes[field] = new
        if changes:
            CostSettings.objects.filter(pk=item.pk).update(**changes)

def noop(apps, schema_editor):
    pass

class Migration(migrations.Migration):
    dependencies = [("catalog", "0009_delete_vehiclecostrule_and_more")]
    operations = [migrations.RunPython(update_legacy_defaults, noop)]
