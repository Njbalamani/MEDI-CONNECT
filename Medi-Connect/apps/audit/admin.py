from django.contrib import admin

from .models import AuditLog


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("id", "action", "actor", "target_model", "target_id", "patient", "ip_address", "created_at")
    list_filter = ("action", "target_model", "created_at")
    search_fields = ("action", "actor__email", "patient__user__email", "ip_address")
    readonly_fields = ("created_at",)
    date_hierarchy = "created_at"
    ordering = ("-created_at",)
