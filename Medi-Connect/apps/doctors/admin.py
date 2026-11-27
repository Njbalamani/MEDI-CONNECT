from django.contrib import admin

from apps.doctors.models import AppointmentSlot, Department, DoctorProfile, DoctorSchedule


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "head", "created_at")
    search_fields = ("name", "code", "head__email")
    list_filter = ("created_at",)
    readonly_fields = ("created_at",)
    ordering = ("name",)


@admin.register(DoctorProfile)
class DoctorProfileAdmin(admin.ModelAdmin):
    list_display = (
        "doctor_id",
        "user",
        "department",
        "specialization",
        "license_number",
        "consultation_fee",
        "is_accepting_patients",
    )
    search_fields = (
        "doctor_id",
        "user__email",
        "user__first_name",
        "user__last_name",
        "department__name",
        "license_number",
    )
    list_filter = ("department", "is_accepting_patients", "created_at")
    readonly_fields = ("doctor_id", "created_at", "updated_at")


@admin.register(DoctorSchedule)
class DoctorScheduleAdmin(admin.ModelAdmin):
    list_display = ("doctor", "weekday", "start_time", "end_time", "slot_duration_minutes", "is_active")
    search_fields = ("doctor__doctor_id", "doctor__user__email")
    list_filter = ("weekday", "is_active", "slot_duration_minutes")
    ordering = ("doctor", "weekday", "start_time")


@admin.register(AppointmentSlot)
class AppointmentSlotAdmin(admin.ModelAdmin):
    list_display = ("doctor", "date", "start_time", "end_time", "is_available", "created_at")
    search_fields = ("doctor__doctor_id", "doctor__user__email")
    list_filter = ("is_available", "date", "doctor__department")
    date_hierarchy = "date"
    ordering = ("date", "start_time")
