from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

WEEKDAY_CHOICES = (
    (0, "Monday"),
    (1, "Tuesday"),
    (2, "Wednesday"),
    (3, "Thursday"),
    (4, "Friday"),
    (5, "Saturday"),
    (6, "Sunday"),
)


class Department(models.Model):
    name = models.CharField(max_length=150, unique=True)
    code = models.CharField(max_length=30, unique=True)
    description = models.TextField(blank=True)
    head = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="headed_departments",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name


class DoctorProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="doctor_profile",
    )
    doctor_id = models.CharField(max_length=20, unique=True, editable=False)
    department = models.ForeignKey(
        "doctors.Department",
        on_delete=models.CASCADE,
        related_name="doctors",
    )
    specialization = models.CharField(max_length=150)
    license_number = models.CharField(max_length=100, unique=True)
    consultation_fee = models.DecimalField(max_digits=10, decimal_places=2)
    years_experience = models.PositiveIntegerField(default=0)
    bio = models.TextField(blank=True)
    is_accepting_patients = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("doctor_id",)

    def __str__(self):
        return f"{self.doctor_id} - {self.user}"


class DoctorSchedule(models.Model):
    doctor = models.ForeignKey(
        "doctors.DoctorProfile",
        on_delete=models.CASCADE,
        related_name="schedules",
    )
    weekday = models.PositiveSmallIntegerField(choices=WEEKDAY_CHOICES)
    start_time = models.TimeField()
    end_time = models.TimeField()
    slot_duration_minutes = models.PositiveSmallIntegerField(default=30)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["doctor", "weekday", "start_time"],
                name="uniq_doctor_weekday_start",
            )
        ]
        indexes = [models.Index(fields=["doctor", "weekday", "is_active"], name="idx_schedule_doctor_day")]
        ordering = ("doctor", "weekday", "start_time")

    def __str__(self):
        return f"{self.doctor} - {self.get_weekday_display()}"

    def clean(self):
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            raise ValidationError({"end_time": "End time must be after start time."})
        if self.slot_duration_minutes <= 0:
            raise ValidationError({"slot_duration_minutes": "Slot duration must be greater than zero."})


class AppointmentSlot(models.Model):
    doctor = models.ForeignKey(
        "doctors.DoctorProfile",
        on_delete=models.CASCADE,
        related_name="slots",
    )
    date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    is_available = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["doctor", "date", "start_time"],
                name="uniq_doctor_date_start",
            )
        ]
        indexes = [
            models.Index(fields=["doctor", "date", "is_available"], name="idx_slot_doctor_date_available")
        ]
        ordering = ("date", "start_time")

    def __str__(self):
        return f"{self.doctor} - {self.date} {self.start_time}"

    def clean(self):
        if self.start_time and self.end_time and self.end_time <= self.start_time:
            raise ValidationError({"end_time": "End time must be after start time."})
