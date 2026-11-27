from django.db import models


class Appointment(models.Model):
    class Status(models.TextChoices):
        REQUESTED = "requested", "Requested"
        CONFIRMED = "confirmed", "Confirmed"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"
        NO_SHOW = "no_show", "No show"

    REQUESTED = Status.REQUESTED
    CONFIRMED = Status.CONFIRMED
    COMPLETED = Status.COMPLETED
    CANCELLED = Status.CANCELLED
    NO_SHOW = Status.NO_SHOW
    STATUS_CHOICES = Status.choices

    patient = models.ForeignKey(
        "patients.PatientProfile",
        on_delete=models.CASCADE,
        related_name="appointments",
    )
    doctor = models.ForeignKey(
        "doctors.DoctorProfile",
        on_delete=models.CASCADE,
        related_name="appointments",
    )
    slot = models.OneToOneField(
        "doctors.AppointmentSlot",
        on_delete=models.CASCADE,
        related_name="appointment",
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.REQUESTED)
    reason = models.TextField()
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"Appointment #{self.pk} - {self.patient} with {self.doctor}"

    @property
    def date(self):
        return self.slot.date if self.slot_id else None

    @property
    def start_time(self):
        return self.slot.start_time if self.slot_id else None

    @property
    def end_time(self):
        return self.slot.end_time if self.slot_id else None
