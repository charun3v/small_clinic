from django.conf import settings


def clinic_context(request):
    return {
        "CLINIC_NAME": settings.CLINIC_NAME,
        "CLINIC_SUBTITLE": settings.CLINIC_SUBTITLE,
        "CLINIC_ADDRESS": settings.CLINIC_ADDRESS,
        "CLINIC_PHONE": settings.CLINIC_PHONE,
    }
