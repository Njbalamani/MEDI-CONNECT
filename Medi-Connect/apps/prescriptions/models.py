from django.db import models


class Prescription(models.Model):
    appointment = models.ForeignKey(
        "appointments.Appointment",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="prescriptions",
    )
    patient = models.ForeignKey(
        "patients.PatientProfile",
        on_delete=models.CASCADE,
        related_name="prescriptions",
    )
    doctor = models.ForeignKey(
        "doctors.DoctorProfile",
        on_delete=models.CASCADE,
        related_name="prescriptions",
    )
    issued_at = models.DateTimeField(auto_now_add=True)
    clinical_summary = models.TextField()
    follow_up_date = models.DateField(null=True, blank=True)
    pdf_file = models.FileField(upload_to="prescriptions/", blank=True)

    class Meta:
        ordering = ("-issued_at",)

    def __str__(self):
        return f"Prescription #{self.pk} - {self.patient}"


class PrescriptionItem(models.Model):
    prescription = models.ForeignKey(
        Prescription,
        on_delete=models.CASCADE,
        related_name="items",
    )
    medicine_name = models.CharField(max_length=200)
    dosage = models.CharField(max_length=100)
    frequency = models.CharField(max_length=100)
    duration_days = models.PositiveIntegerField(null=True, blank=True)
    instructions = models.TextField(blank=True)

    class Meta:
        ordering = ("id",)

    def __str__(self):
        return f"{self.medicine_name} - {self.dosage}"
