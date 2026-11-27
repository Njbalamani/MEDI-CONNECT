from django.conf import settings


def platform_context(request):
    config = getattr(settings, "MEDICONNECT", {})
    return {
        "platform_name": config.get("PLATFORM_NAME", "MediConnect"),
        "hospital_name": config.get("HOSPITAL_NAME", "MediConnect General Hospital"),
        "appointment_horizon_days": config.get("APPOINTMENT_HORIZON_DAYS", 30),
    }
