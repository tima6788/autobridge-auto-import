from django.conf import settings

from .models import CostSettings

def runtime_links(request):
    social = CostSettings.objects.first()
    return {
        "telegram_bot_link": settings.TELEGRAM_BOT_LINK or (social.telegram_url if social else "https://t.me/"),
        "instagram_profile_url": social.instagram_url if social else "https://www.instagram.com/",
    }
