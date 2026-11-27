from django.conf import settings
from django.db import models


class Notification(models.Model):
    class Category(models.TextChoices):
        GENERAL = "general", "General"
        APPOINTMENT = "appointment", "Appointment"
        PRESCRIPTION = "prescription", "Prescription"
        BILLING = "billing", "Billing"
        SYSTEM = "system", "System"

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    title = models.CharField(max_length=200)
    body = models.TextField()
    category = models.CharField(max_length=30, choices=Category.choices, default=Category.GENERAL)
    is_read = models.BooleanField(default=False)
    related_url = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=["recipient", "is_read", "-created_at"], name="notif_recipient_read_idx"),
            models.Index(fields=["recipient", "category", "-created_at"], name="idx_notification_recipient_cat"),
        ]

    def __str__(self):
        return f"{self.title} - {self.recipient}"

    def mark_read(self, save=True):
        self.is_read = True
        if save:
            self.save(update_fields=["is_read"])
        return self
