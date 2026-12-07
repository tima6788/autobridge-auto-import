from django.contrib.auth.tokens import PasswordResetTokenGenerator

from .models import CustomerProfile


class DemoPasswordResetTokenGenerator(PasswordResetTokenGenerator):
    """Use a per-account nonce so issuing a newer link revokes older links."""

    def _make_hash_value(self, user, timestamp):
        value = super()._make_hash_value(user, timestamp)
        try:
            nonce = user.customer_profile.password_reset_nonce
        except CustomerProfile.DoesNotExist:
            nonce = ""
        return f"{value}{nonce}"


demo_password_reset_token_generator = DemoPasswordResetTokenGenerator()
