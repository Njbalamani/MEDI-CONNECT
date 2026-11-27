from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.db import IntegrityError, models, transaction
from django.utils import timezone


def to_decimal(value):
    if value is None:
        return Decimal("0.00")
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"Invalid decimal value: {value!r}") from exc


def _default_invoice_number():
    today = timezone.localdate().strftime("%Y%m%d")
    prefix = f"INV-{today}-"
    last_number = (
        Invoice.objects.filter(invoice_number__startswith=prefix)
        .order_by("-invoice_number")
        .values_list("invoice_number", flat=True)
        .first()
    )
    sequence = 1
    if last_number:
        try:
            sequence = int(str(last_number).rsplit("-", 1)[-1]) + 1
        except (IndexError, ValueError):
            sequence = 1
    return f"{prefix}{sequence:04d}"


def _default_due_date():
    return timezone.localdate() + timedelta(days=14)


class Invoice(models.Model):
    class Status(models.TextChoices):
        UNPAID = "unpaid", "Unpaid"
        PAID = "paid", "Paid"
        REFUNDED = "refunded", "Refunded"
        OVERDUE = "overdue", "Overdue"

    UNPAID = Status.UNPAID
    PAID = Status.PAID
    REFUNDED = Status.REFUNDED
    OVERDUE = Status.OVERDUE
    STATUS_CHOICES = Status.choices

    invoice_number = models.CharField(max_length=30, unique=True, default=_default_invoice_number)
    patient = models.ForeignKey(
        "patients.PatientProfile",
        on_delete=models.CASCADE,
        related_name="invoices",
    )
    appointment = models.ForeignKey(
        "appointments.Appointment",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="invoices",
    )
    issue_date = models.DateField(default=timezone.localdate)
    due_date = models.DateField(default=_default_due_date)
    consultation_fee = models.DecimalField(max_digits=10, decimal_places=2)
    tax_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    total_amount = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.UNPAID)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ("-issue_date",)

    def __str__(self):
        return self.invoice_number

    def save(self, *args, **kwargs):
        self.consultation_fee = to_decimal(self.consultation_fee)
        self.tax_amount = to_decimal(self.tax_amount)
        self.discount_amount = to_decimal(self.discount_amount)
        self.total_amount = self.consultation_fee + self.tax_amount - self.discount_amount
        if not self.invoice_number:
            self.invoice_number = _default_invoice_number()

        update_fields = kwargs.get("update_fields")
        if update_fields is not None and self.pk is not None:
            kwargs["update_fields"] = set(update_fields) | {"invoice_number", "total_amount"}

        try:
            with transaction.atomic():
                return super().save(*args, **kwargs)
        except IntegrityError as exc:
            if "invoice_number" not in str(exc).lower():
                raise
            self.invoice_number = _default_invoice_number()
            return super().save(*args, **kwargs)


class Payment(models.Model):
    class Status(models.TextChoices):
        CREATED = "created", "Created"
        AUTHORIZED = "authorized", "Authorized"
        CAPTURED = "captured", "Captured"
        FAILED = "failed", "Failed"
        REFUNDED = "refunded", "Refunded"

    CREATED = Status.CREATED
    AUTHORIZED = Status.AUTHORIZED
    CAPTURED = Status.CAPTURED
    FAILED = Status.FAILED
    REFUNDED = Status.REFUNDED
    STATUS_CHOICES = Status.choices

    invoice = models.ForeignKey(
        Invoice,
        on_delete=models.CASCADE,
        related_name="payments",
    )
    provider = models.CharField(max_length=30, default="razorpay")
    razorpay_order_id = models.CharField(max_length=100, blank=True)
    razorpay_payment_id = models.CharField(max_length=100, blank=True)
    razorpay_signature = models.CharField(max_length=255, blank=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.CREATED)
    method = models.CharField(max_length=30, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"Payment #{self.pk} - {self.invoice}"
