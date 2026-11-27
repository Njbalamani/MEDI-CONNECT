from django.conf import settings
from django.db import models

from apps.core.validators import validate_document


class PatientProfile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="patient_profile",
    )
    patient_id = models.CharField(max_length=20, unique=True, editable=False)
    emergency_contact_name = models.CharField(max_length=150, blank=True)
    emergency_contact_phone = models.CharField(max_length=30, blank=True)
    insurance_provider = models.CharField(max_length=150, blank=True)
    insurance_number = models.CharField(max_length=100, blank=True)
    blood_group = models.CharField(max_length=10, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("patient_id",)

    def __str__(self):
        return self.patient_id


class MedicalRecord(models.Model):
    patient = models.ForeignKey(
        "patients.PatientProfile",
        on_delete=models.CASCADE,
        related_name="medical_records",
    )
    doctor = models.ForeignKey(
        "doctors.DoctorProfile",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="medical_records",
    )
    title = models.CharField(max_length=200)
    record_type = models.CharField(max_length=50)
    description = models.TextField()
    record_date = models.DateField()
    document = models.FileField(
        upload_to="medical_records/",
        validators=[validate_document],
        blank=True,
        null=True,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_medical_records",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-record_date",)

    def __str__(self):
        return f"{self.patient} - {self.title}"
