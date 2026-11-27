from django.contrib import admin

from apps.patients.models import MedicalRecord, PatientProfile


@admin.register(PatientProfile)
class PatientProfileAdmin(admin.ModelAdmin):
    list_display = (
        "patient_id",
        "user",
        "emergency_contact_name",
        "emergency_contact_phone",
        "insurance_provider",
        "created_at",
    )
    search_fields = (
        "patient_id",
        "user__email",
        "user__first_name",
        "user__last_name",
        "emergency_contact_name",
        "insurance_number",
    )
    list_filter = ("blood_group", "insurance_provider", "created_at")
    readonly_fields = ("patient_id", "created_at", "updated_at")
    ordering = ("patient_id",)


@admin.register(MedicalRecord)
class MedicalRecordAdmin(admin.ModelAdmin):
    list_display = ("title", "patient", "doctor", "record_type", "record_date", "created_by", "created_at")
    search_fields = (
        "title",
        "patient__patient_id",
        "patient__user__email",
        "doctor__doctor_id",
        "doctor__user__email",
    )
    list_filter = ("record_type", "record_date", "created_at")
    date_hierarchy = "record_date"
