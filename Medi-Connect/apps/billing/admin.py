from django.contrib import admin

from .models import Invoice, Payment


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ("invoice_number", "patient", "appointment", "issue_date", "due_date", "total_amount", "status")
    list_filter = ("status", "issue_date", "due_date")
    search_fields = (
        "invoice_number",
        "patient__patient_id",
        "patient__user__email",
        "patient__user__first_name",
        "patient__user__last_name",
        "appointment__doctor__doctor_id",
        "appointment__doctor__user__email",
    )
    readonly_fields = ("invoice_number", "issue_date", "total_amount")
    date_hierarchy = "issue_date"
    list_select_related = ("patient__user", "appointment__doctor__user")


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ("pk", "invoice", "provider", "amount", "status", "method", "paid_at", "created_at")
    list_filter = ("provider", "status", "method", "created_at", "paid_at")
    search_fields = (
        "invoice__invoice_number",
        "invoice__patient__patient_id",
        "invoice__patient__user__email",
        "razorpay_order_id",
        "razorpay_payment_id",
    )
    readonly_fields = ("created_at", "paid_at")
    date_hierarchy = "created_at"
    list_select_related = ("invoice__patient__user",)
