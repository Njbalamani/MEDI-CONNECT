from uuid import uuid4

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction

from apps.accounts.models import User
from apps.appointments.models import Appointment
from apps.core.audit import log_action
from apps.core.pdf import build_simple_pdf
from apps.doctors.models import DoctorProfile
from apps.notifications.services import create_notification
from apps.notifications.tasks import send_email_notification
from apps.patients.models import PatientProfile

from .models import Prescription, PrescriptionItem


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


def _value(source, name, default=None):
    if isinstance(source, dict):
        return source.get(name, default)
    return getattr(source, name, default)


def _normalize_items(items):
    normalized = []
    for item in items or []:
        medicine_name = _value(item, "medicine_name")
        dosage = _value(item, "dosage")
        if not medicine_name or not dosage:
            raise ValueError("Each prescription item requires medicine_name and dosage.")

        duration_days = _value(item, "duration_days")
        if duration_days is not None and duration_days != "":
            try:
                duration_days = int(duration_days)
            except (TypeError, ValueError) as exc:
                raise ValueError("duration_days must be a non-negative integer.") from exc
            if duration_days < 0:
                raise ValueError("duration_days must be a non-negative integer.")
        else:
            duration_days = None

        normalized.append(
            {
                "medicine_name": str(medicine_name).strip(),
                "dosage": str(dosage).strip(),
                "frequency": str(_value(item, "frequency", "") or "").strip(),
                "duration_days": duration_days,
                "instructions": str(_value(item, "instructions", "") or ""),
            }
        )
    return normalized


@transaction.atomic
def create_prescription(
    doctor_user,
    patient_id,
    items,
    clinical_summary="",
    appointment_id=None,
    follow_up_date=None,
):
    if getattr(doctor_user, "role", None) != User.DOCTOR:
        raise ValueError("Only doctors can create prescriptions.")
    try:
        doctor = DoctorProfile.objects.select_related("user").get(user=doctor_user)
    except DoctorProfile.DoesNotExist as exc:
        raise ValueError("Doctor profile not found.") from exc
    try:
        patient = PatientProfile.objects.select_related("user").get(pk=patient_id)
    except (PatientProfile.DoesNotExist, TypeError, ValueError) as exc:
        raise ValueError("Patient profile not found.") from exc

    appointment = None
    if appointment_id is not None:
        try:
            appointment = Appointment.objects.select_related("doctor", "patient__user").get(pk=appointment_id)
        except (Appointment.DoesNotExist, TypeError, ValueError) as exc:
            raise ValueError("Appointment not found.") from exc
        if appointment.doctor_id != doctor.pk or appointment.patient_id != patient.pk:
            raise ValueError("Appointment does not belong to the selected doctor and patient.")

    normalized_items = _normalize_items(items)

    with transaction.atomic():
        prescription = Prescription.objects.create(
            appointment=appointment,
            patient=patient,
            doctor=doctor,
            clinical_summary=clinical_summary or "",
            follow_up_date=follow_up_date,
        )
        PrescriptionItem.objects.bulk_create(
            [PrescriptionItem(prescription=prescription, **item) for item in normalized_items]
        )
        log_action(
            actor=doctor_user,
            action="prescription.created",
            target=prescription,
            patient=patient,
            metadata={
                "item_count": len(normalized_items),
                "appointment_id": appointment.pk if appointment is not None else None,
            },
        )
        _notify(
            getattr(patient, "user", None),
            "New prescription",
            f"Dr. {_display_name(doctor)} issued a new prescription on {prescription.issued_at.date()}.",
            "prescription",
        )
    return prescription


def _item_table_text(prescription):
    rows = []
    for index, item in enumerate(prescription.items.all(), start=1):
        duration = f"{item.duration_days} day(s)" if item.duration_days is not None else "-"
        rows.append(
            f"{index}. {item.medicine_name} | {item.dosage} | {item.frequency or '-'} | {duration} | {item.instructions or ''}"
        )
    return "\n".join(rows) if rows else "No items recorded."


def generate_prescription_pdf(prescription):
    config = getattr(settings, "MEDICONNECT", {})
    hospital_name = config.get("HOSPITAL_NAME") or "MediConnect General Hospital"
    issued_at = getattr(prescription, "issued_at", None)

    lines = [
        hospital_name,
        f"Prescription ID: {prescription.pk or ''}",
        f"Issued: {issued_at.strftime('%Y-%m-%d %H:%M') if issued_at else ''}",
        f"Patient: {_display_name(prescription.patient)}",
        f"Doctor: {_display_name(prescription.doctor)}",
        "",
        "Clinical summary:",
        prescription.clinical_summary or "",
        "",
        "Medicines:",
        _item_table_text(prescription),
    ]
    if prescription.follow_up_date:
        lines.append(f"Follow-up date: {prescription.follow_up_date}")

    content = build_simple_pdf(f"Prescription - {hospital_name}", lines)
    file_name = f"prescription-{prescription.pk or uuid4().hex}.pdf"
    prescription.pdf_file.save(file_name, ContentFile(content), save=True)
    return content
