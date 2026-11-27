import logging

from django.conf import settings
from django.core.cache import cache

from .models import Notification

logger = logging.getLogger(__name__)

EMAIL_CACHE_PREFIX = "mediconnect:notification-email:"
EMAIL_CACHE_TIMEOUT = 300


def notification_email_cache_key(notification_id):
    return f"{EMAIL_CACHE_PREFIX}{notification_id}"


def _normalize_category(category):
    allowed = {value for value, _label in Notification.Category.choices}
    if category not in allowed:
        return Notification.Category.GENERAL
    return category


def create_notification(recipient, title, body, category="general", related_url="", email=True, **kwargs):
    category = kwargs.pop("notification_type", category)
    if kwargs:
        unexpected = ", ".join(sorted(kwargs))
        raise TypeError(f"Unexpected keyword arguments: {unexpected}")

    notification = Notification.objects.create(
        recipient=recipient,
        title=str(title or "")[:200],
        body=str(body or ""),
        category=_normalize_category(category),
        related_url=str(related_url or "")[:500],
    )

    recipient_email = getattr(recipient, "email", "")
    if email and recipient_email:
        from .tasks import send_email_notification

        cache.set(notification_email_cache_key(notification.pk), "queued", EMAIL_CACHE_TIMEOUT)
        if getattr(settings, "CELERY_TASK_ALWAYS_EAGER", False):
            try:
                send_email_notification(notification.pk)
            except Exception:
                logger.exception("Unable to send notification email %s.", notification.pk)
        else:
            try:
                send_email_notification.delay(notification.pk)
            except Exception:
                logger.exception("Unable to queue notification email %s; sending inline.", notification.pk)
                try:
                    send_email_notification(notification.pk)
                except Exception:
                    logger.exception("Unable to send notification email %s inline.", notification.pk)

    return notification
