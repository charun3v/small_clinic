from django.conf import settings
from django.db.utils import OperationalError, ProgrammingError


def clinic_context(request):
    try:
        from appointments.models import ClinicSettings

        cfg = ClinicSettings.get_solo()
        return {
            "CLINIC_NAME": cfg.clinic_name,
            "CLINIC_SUBTITLE": cfg.clinic_subtitle,
            "CLINIC_ADDRESS": cfg.clinic_address,
            "CLINIC_PHONE": cfg.clinic_phone,
            "CONSULT_TIME_MINUTES": cfg.consult_time_minutes,
        }
    except (OperationalError, ProgrammingError):
        return {
            "CLINIC_NAME": settings.CLINIC_NAME,
            "CLINIC_SUBTITLE": settings.CLINIC_SUBTITLE,
            "CLINIC_ADDRESS": settings.CLINIC_ADDRESS,
            "CLINIC_PHONE": settings.CLINIC_PHONE,
            "CONSULT_TIME_MINUTES": 10,
        }
