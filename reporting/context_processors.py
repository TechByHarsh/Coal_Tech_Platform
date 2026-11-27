"""Small context processor exposing non-secret site settings to templates."""
from django.conf import settings


def site_settings(request):
    return {
        "app_name": "CoalReport AI",
        "app_tagline": "Turning Mining Data into Meaningful Insights.",
        "max_upload_mb": settings.MAX_UPLOAD_SIZE_MB,
        "ai_configured": bool(settings.GEMINI_API_KEY),
    }
