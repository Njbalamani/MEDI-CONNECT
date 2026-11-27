from django.contrib import admin

from .models import Appointment


@admin.register(Appointment)
class AppointmentAdmin(admin.ModelAdmin):
    list_display = ("pk", "patient", "doctor", "slot", "status", "created_at", "cancelled_at")
    list_filter = ("status", "created_at", "updated_at", "cancelled_at")
    search_fields = (
        "patient__patient_id",
        "patient__user__email",
        "patient__user__first_name",
        "patient__user__last_name",
        "doctor__doctor_id",
        "doctor__user__email",
        "doctor__user__first_name",
        "doctor__user__last_name",
        "reason",
    )
    readonly_fields = ("created_at", "updated_at", "cancelled_at")
    date_hierarchy = "created_at"
    list_select_related = ("patient__user", "doctor__user", "slot")
