import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Create or restore the configured demo administrator account."

    def handle(self, *args, **options):
        username = os.environ.get("DEMO_ADMIN_USERNAME", "").strip()
        email = os.environ.get("DEMO_ADMIN_EMAIL", "").strip()
        password = os.environ.get("DEMO_ADMIN_PASSWORD", "")
        if not username or not email or not password:
            raise CommandError(
                "Set DEMO_ADMIN_USERNAME, DEMO_ADMIN_EMAIL, and DEMO_ADMIN_PASSWORD."
            )

        user_model = get_user_model()
        user, created = user_model.objects.get_or_create(
            username=username,
            defaults={"email": email, "is_active": True},
        )

        changed_fields = []
        if user.email != email:
            user.email = email
            changed_fields.append("email")
        if not user.is_active:
            user.is_active = True
            changed_fields.append("is_active")
        if not user.is_staff:
            user.is_staff = True
            changed_fields.append("is_staff")
        if not user.is_superuser:
            user.is_superuser = True
            changed_fields.append("is_superuser")

        # Render's demo SQLite database may be recreated on a deploy. Keep the
        # configured credential usable by restoring it from the secret env var.
        if not user.check_password(password):
            user.set_password(password)
            changed_fields.append("password")

        if created or changed_fields:
            user.save(update_fields=changed_fields or None)

        self.stdout.write(self.style.SUCCESS("Demo administrator is ready."))
