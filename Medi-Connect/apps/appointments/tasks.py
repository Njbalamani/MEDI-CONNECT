from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.utils import timezone

from apps.doctors.models import DoctorProfile

from .services import generate_slots


@shared_task
def generate_upcoming_slots():
    today = timezone.localdate()
    config = getattr(settings, "MEDICONNECT", {})
    horizon_days = int(config.get("APPOINTMENT_HORIZON_DAYS", 30))
    doctors = DoctorProfile.objects.filter(is_accepting_patients=True, user__is_active=True)
    generated = 0
    for doctor in doctors:
        generated += generate_slots(doctor, today, today + timedelta(days=horizon_days))
    return generated
