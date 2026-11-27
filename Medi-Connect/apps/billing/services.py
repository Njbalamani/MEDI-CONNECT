from uuid import uuid4

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.utils import timezone

from apps.core.audit import log_action
from apps.core.pdf import build_simple_pdf
from apps.notifications.services import create_notification
from apps.notifications.tasks import send_email_notification

from .models import Invoice, Payment, to_decimal


def _display_name(profile):
    user = getattr(profile, "user", None)
    getter = getattr(user, "get_full_name", None)
    full_name = getter() if callable(getter) else ""
    if full_name and str(full_name).strip():
        return str(full_name).strip()
    email = getattr(user, "email", None)
    if email:
        return str(email)
    return str(profile)


def _notify(user, title, message, notification_type):
    if user is None:
        return
    create_notification(user, title, message, notification_type=notification_type)
    sender = getattr(send_email_notification, "delay", send_email_notification)
    sender(getattr(user, "email", None), title, message)


def _param(params, *names):
    for name in names:
        value = params.get(name)
        if value:
            return value
    return None


def _razorpay_config():
    config = getattr(settings, "MEDICONNECT", {})
    key_id = str(config.get("RAZORPAY_KEY_ID") or "").strip()
    key_secret = str(config.get("RAZORPAY_KEY_SECRET") or "").strip()
    test_mode = bool(config.get("RAZORPAY_TEST_MODE", True))
    return config, key_id, key_secret, test_mode


def create_invoice_for_appointment(appointment, tax_amount=0, discount_amount=0):
    doctor = getattr(appointment, "doctor", None)
    if doctor is None:
        raise ValueError("Appointment doctor not found.")

    invoice = Invoice.objects.create(
        patient=appointment.patient,
        appointment=appointment,
        consultation_fee=to_decimal(doctor.consultation_fee),
        tax_amount=to_decimal(tax_amount),
        discount_amount=to_decimal(discount_amount),
    )
    log_action(
        actor=None,
        action="invoice.created",
        target=invoice,
        patient=appointment.patient,
        metadata={
            "appointment_id": appointment.pk,
            "total_amount": str(invoice.total_amount),
        },
    )
    _notify(
        getattr(appointment.patient, "user", None),
        "Invoice created",
        f"Invoice {invoice.invoice_number} for {invoice.total_amount} has been created.",
        "billing",
    )
    return invoice


def create_razorpay_order(invoice):
    config, key_id, key_secret, test_mode = _razorpay_config()
    amount_paise = int(to_decimal(invoice.total_amount) * 100)
    notes = {
        "invoice_id": str(invoice.pk),
        "invoice_number": str(invoice.invoice_number),
    }
    if invoice.appointment_id:
        notes["appointment_id"] = str(invoice.appointment_id)

    if key_id and key_secret:
        try:
            import razorpay

            client = razorpay.Client(auth=(key_id, key_secret))
            order = client.order.create(
                {
                    "amount": amount_paise,
                    "currency": "INR",
                    "receipt": str(invoice.invoice_number),
                    "notes": notes,
                }
            )
        except Exception as exc:
            raise ValueError("Unable to create Razorpay order.") from exc
        order_id = str((order or {}).get("id") or "")
        if not order_id:
            raise ValueError("Razorpay did not return an order id.")
        response_key_id = key_id
    else:
        order_id = f"order_test_{uuid4().hex}"
        response_key_id = key_id or "test_key"
        test_mode = True

    Payment.objects.create(
        invoice=invoice,
        provider="razorpay",
        razorpay_order_id=order_id,
        amount=to_decimal(invoice.total_amount),
        status=Payment.Status.CREATED,
        method="razorpay",
    )
    return {
        "order_id": order_id,
        "amount": amount_paise,
        "currency": "INR",
        "key_id": response_key_id,
        "test_mode": test_mode,
    }


@transaction.atomic
def verify_razorpay_payment(params, invoice, user=None):
    params = params or {}
    payment_id = str(_param(params, "razorpay_payment_id", "payment_id") or "")
    order_id = str(_param(params, "razorpay_order_id", "order_id") or "")
    signature = str(_param(params, "razorpay_signature", "signature") or "")
    config, key_id, key_secret, test_mode = _razorpay_config()

    payment = None
    if order_id:
        payment = Payment.objects.filter(invoice=invoice, razorpay_order_id=order_id).order_by("-created_at").first()
    if payment is None:
        payment = Payment(
            invoice=invoice,
            provider="razorpay",
            razorpay_order_id=order_id,
            amount=to_decimal(invoice.total_amount),
        )

    if key_id and key_secret:
        if not (payment_id and order_id and signature):
            raise ValueError("Missing Razorpay payment details.")
        try:
            import razorpay

            razorpay.Utility.verify_payment_signature(
                {
                    "razorpay_payment_id": payment_id,
                    "razorpay_order_id": order_id,
                    "razorpay_signature": signature,
                }
            )
        except Exception as exc:
            raise ValueError("Invalid Razorpay payment signature.") from exc
    else:
        order_matches = bool(order_id and payment.razorpay_order_id and payment.razorpay_order_id == order_id)
        test_payment = payment_id.startswith("pay_test_")
        if not (order_matches or test_payment):
            raise ValueError("Invalid test payment details.")

    if payment_id:
        payment.razorpay_payment_id = payment_id
    if signature:
        payment.razorpay_signature = signature
    method = _param(params, "method", "payment_method")
    payment.method = str(method) if method else (payment.method or "razorpay")
    payment.status = Payment.Status.CAPTURED
    payment.paid_at = timezone.now()
    payment.save()

    invoice.status = Invoice.Status.PAID
    invoice.save(update_fields=["status"])

    log_action(
        actor=user,
        action="payment.captured",
        target=payment,
        patient=invoice.patient,
        metadata={
            "invoice_id": invoice.pk,
            "invoice_number": invoice.invoice_number,
            "payment_id": payment.razorpay_payment_id,
        },
    )
    _notify(
        getattr(invoice.patient, "user", None),
        "Payment received",
        f"Payment for invoice {invoice.invoice_number} of {invoice.total_amount} was received.",
        "billing",
    )
    return payment


def generate_receipt_pdf(invoice):
    config = getattr(settings, "MEDICONNECT", {})
    hospital_name = config.get("HOSPITAL_NAME") or "MediConnect General Hospital"
    payment = invoice.payments.filter(status=Payment.Status.CAPTURED).order_by("-paid_at", "-created_at").first()
    appointment = getattr(invoice, "appointment", None)
    doctor_name = _display_name(appointment.doctor) if appointment and getattr(appointment, "doctor", None) else "N/A"

    lines = [
        hospital_name,
        "Payment receipt",
        f"Invoice: {invoice.invoice_number}",
        f"Issue date: {invoice.issue_date}",
        f"Due date: {invoice.due_date}",
        f"Patient: {_display_name(invoice.patient)}",
        f"Doctor: {doctor_name}",
        "",
        f"Consultation fee: {to_decimal(invoice.consultation_fee):.2f}",
        f"Tax: {to_decimal(invoice.tax_amount):.2f}",
        f"Discount: {to_decimal(invoice.discount_amount):.2f}",
        f"Total: {to_decimal(invoice.total_amount):.2f}",
        f"Status: {invoice.get_status_display()}",
    ]
    if payment is not None:
        lines.append(f"Payment reference: {payment.razorpay_payment_id or payment.pk}")
        lines.append(f"Paid at: {payment.paid_at or payment.created_at}")

    content = build_simple_pdf(f"Receipt - {hospital_name}", lines)
    for field_name in ("receipt_file", "receipt_pdf", "pdf_file"):
        field = getattr(invoice, field_name, None)
        if field is not None and hasattr(field, "save"):
            field.save(f"receipt-{invoice.invoice_number}.pdf", ContentFile(content), save=True)
            break
    return content
