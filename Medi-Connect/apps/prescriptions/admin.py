from django.contrib import admin

from .models import Prescription, PrescriptionItem


class PrescriptionItemInline(admin.TabularInline):
    model = PrescriptionItem
    extra = 1


@admin.register(Prescription)
class PrescriptionAdmin(admin.ModelAdmin):
    inlines = (PrescriptionItemInline,)
    list_display = ("pk", "patient", "doctor", "appointment", "issued_at", "follow_up_date", "pdf_file")
    list_filter = ("issued_at", "follow_up_date")
    search_fields = (
        "patient__patient_id",
        "patient__user__email",
        "patient__user__first_name",
        "patient__user__last_name",
        "doctor__doctor_id",
        "doctor__user__email",
        "clinical_summary",
    )
    readonly_fields = ("issued_at",)
    date_hierarchy = "issued_at"
    list_select_related = ("patient__user", "doctor__user", "appointment")


@admin.register(PrescriptionItem)
class PrescriptionItemAdmin(admin.ModelAdmin):
    list_display = ("prescription", "medicine_name", "dosage", "frequency", "duration_days")
    search_fields = ("prescription__pk", "medicine_name", "dosage", "frequency")
    list_filter = ("duration_days",)
