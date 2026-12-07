import csv

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from catalog.copart_csv import import_copart_csv
from catalog.models import Vehicle


class Command(BaseCommand):
    help = "Load the safe sample vehicle catalog when the database is empty."

    def handle(self, *args, **options):
        if Vehicle.objects.exists():
            self.stdout.write("Vehicle catalog is not empty; demo import skipped.")
            return

        demo_csv = settings.BASE_DIR / "data" / "copart_demo.csv"
        if not demo_csv.is_file():
            raise CommandError(f"Demo catalog file not found: {demo_csv}")

        if not Vehicle.objects.exists():
            with demo_csv.open("rb") as source:
                result = import_copart_csv(source, filename=demo_csv.name)

            if not result["created"]:
                raise CommandError("Demo CSV did not create any vehicle records.")

            self.stdout.write(self.style.SUCCESS(
                f"Loaded {result['created']} demo vehicles from {demo_csv.name}."
            ))
        else:
            self.stdout.write("Vehicle catalog is not empty; demo import skipped.")

        # Backfill photos on an already-seeded catalog without replacing images
        # uploaded or configured by an administrator.
        with demo_csv.open(encoding="utf-8-sig", newline="") as source:
            demo_rows = csv.DictReader(source)
            updated = 0
            for row in demo_rows:
                lot_number = (row.get("Lot Number") or "").strip()
                image_url = (row.get("Image URL") or "").strip()
                if lot_number and image_url:
                    updated += Vehicle.objects.filter(
                        lot_number=lot_number, image_url="", image=""
                    ).update(image_url=image_url)

        if updated:
            self.stdout.write(self.style.SUCCESS(f"Added photos to {updated} demo vehicles."))
