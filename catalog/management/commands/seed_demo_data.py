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

        with demo_csv.open("rb") as source:
            result = import_copart_csv(source, filename=demo_csv.name)

        if not result["created"]:
            raise CommandError("Demo CSV did not create any vehicle records.")

        self.stdout.write(self.style.SUCCESS(
            f"Loaded {result['created']} demo vehicles from {demo_csv.name}."
        ))
