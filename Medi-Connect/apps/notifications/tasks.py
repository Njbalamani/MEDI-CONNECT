from datetime import datetime, timedelta

from celery import shared_task
from django.core.cache import cache
from django.core.mail import send_mail
from django.utils import timezone

from apps.appointments.models import Appointment

from .models import Notification
from .services import create_notification, notification_email_cache_key

REMINDER_CACHE_PREFIX = "mediconnect:appointment-reminder:"
REMINDER_CACHE_TIMEOUT = 86400
EMAIL_CACHE_TIMEOUT = 300


def _display_name(profile):
    user = getattr(profile, "user", None)
    getter = getattr(user, "get_full_name", None)
    full_name = getter() if callable(getter) else ""
    if full_name and str(full_name).strip():
        return str(full_name).strip()
    return str(getattr(user, "email", None) or profile or "there")


def _send_email(recipient_email, subject, body):
    if not recipient_email:
        return 0
    return send_mail(
        str(subject or ""),
        str(body or ""),
        None,
        [str(recipient_email)],
        fail_silently=False,
    )


@shared_task(bind=True, autoretry_for=(Exception,), retry_backoff=True, retry_jitter=True, max_retries=3)
def send_email_notification(self, notification_id, subject=None, message=None):
    if isinstance(notification_id, str) and notification_id.isdigit():
        notification_id = int(notification_id)

    if isinstance(notification_id, int):
        notification = Notification.objects.select_related("recipient").filter(pk=notification_id).first()
        if notification is None:
            return 0
        sent = _send_email(getattr(notification.recipient, "email", ""), notification.title, notification.body)
        if sent:
            cache.set(notification_email_cache_key(notification.pk), "sent", EMAIL_CACHE_TIMEOUT)
        return sent

    if isinstance(notification_id, str) and "@" in notification_id and subject is not None and message is not None:
        candidate = (
            Notification.objects.select_related("recipient")
            .filter(recipient__email__iexact=notification_id, title=subject, body=message)
            .order_by("-created_at")
            .first()
        )
        if candidate is not None and cache.get(notification_email_cache_key(candidate.pk)):
            return 0
        return _send_email(notification_id, subject, message)

    return 0


@shared_task
def send_appointment_reminders():
    now = timezone.now()
    window_end = now + timedelta(hours=24)
    current_timezone = timezone.get_current_timezone()

    appointments = (
        Appointment.objects.filter(
            status=Appointment.Status.CONFIRMED,
            slot__date__gte=timezone.localdate(now),
            slot__date__lte=timezone.localdate(window_end),
        )
        .select_related("patient__user", "doctor__user", "slot")
        .order_by("slot__date", "slot__start_time")
    )

    reminder_count = 0
    title = "Appointment reminder"

    for appointment in appointments:
        slot = appointment.slot
        if slot is None:
            continue
        try:
            starts_at = timezone.make_aware(datetime.combine(slot.date, slot.start_time), current_timezone)
        except Exception:
            continue
        if not now <= starts_at <= window_end:
            continue

        patient_user = getattr(appointment.patient, "user", None)
        doctor_user = getattr(appointment.doctor, "user", None)
        patient_message = (
            f"Reminder: your appointment with {_display_name(appointment.doctor)} is on "
            f"{slot.date} at {slot.start_time}."
        )
        doctor_message = (
            f"Reminder: appointment with {_display_name(appointment.patient)} is on "
            f"{slot.date} at {slot.start_time}."
        )

        recipients = (("patient", patient_user, patient_message), ("doctor", doctor_user, doctor_message))
        for role, user, body in recipients:
            if user is None or not getattr(user, "email", ""):
                continue
            cache_key = f"{REMINDER_CACHE_PREFIX}{appointment.pk}:{role}:{slot.date.isoformat()}"
            if not cache.add(cache_key, 1, REMINDER_CACHE_TIMEOUT):
                continue
            create_notification(
                user,
                title,
                body,
                category=Notification.Category.APPOINTMENT,
                email=True,
            )
            reminder_count += 1

    return reminder_count
