from decimal import Decimal
from datetime import date
from django.db import migrations

def update_rates(apps, schema_editor):
    CostSettings = apps.get_model("catalog", "CostSettings")
    for item in CostSettings.objects.all():
        changes = {"fallback_rate_date": date(2026, 12, 1)}
        if item.usd_byn_rate == Decimal("3.2500"):
            changes["usd_byn_rate"] = Decimal("3.0149")
        if item.eur_byn_rate == Decimal("3.4500"):
            changes["eur_byn_rate"] = Decimal("3.2867")
        CostSettings.objects.filter(pk=item.pk).update(**changes)

def noop(apps, schema_editor):
    pass

class Migration(migrations.Migration):
    dependencies = [("catalog", "0011_costsettings_fallback_rate_date_and_more")]
    operations = [migrations.RunPython(update_rates, noop)]
