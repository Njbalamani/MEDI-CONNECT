from datetime import date, datetime, timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_date

from apps.accounts.models import User
from apps.core.audit import log_action
from apps.core.calendar_utils import build_ics
from apps.doctors.models import AppointmentSlot, DoctorProfile, DoctorSchedule
from apps.notifications.services import create_notification
from apps.notifications.tasks import send_email_notification
from apps.patients.models import PatientProfile

from .models import Appointment

INACTIVE_APPOINTMENT_STATUSES = (Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW)


def _coerce_date(value, default=None):
    if value is None:
        return default
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    parsed = parse_date(str(value))
    if parsed is None:
        raise ValueError("Invalid date value.")
    return parsed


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


def _get_doctor(doctor_id):
    if isinstance(doctor_id, DoctorProfile):
        doctor = doctor_id
    else:
        try:
            doctor = DoctorProfile.objects.select_related("user", "department").get(pk=doctor_id)
        except (DoctorProfile.DoesNotExist, TypeError, ValueError) as exc:
            raise ValueError("Doctor not found.") from exc
    if not doctor.is_accepting_patients:
        raise ValueError("Doctor is not accepting patients.")
    return doctor


def _get_slot(slot_id, lock=False):
    queryset = AppointmentSlot.objects.select_related("doctor__user", "doctor__department")
    if lock:
        queryset = queryset.select_for_update()
    lookup = slot_id.pk if isinstance(slot_id, AppointmentSlot) else slot_id
    try:
        return queryset.get(pk=lookup)
    except (AppointmentSlot.DoesNotExist, TypeError, ValueError) as exc:
        raise ValueError("Slot not found.") from exc


@transaction.atomic
def generate_slots(doctor, start_date, end_date):
    start = _coerce_date(start_date)
    end = _coerce_date(end_date)
    if start is None or end is None:
        raise ValueError("Both start_date and end_date are required.")
    if end < start:
        raise ValueError("end_date cannot be before start_date.")

    schedules = list(DoctorSchedule.objects.filter(doctor=doctor, is_active=True))
    created_count = 0
    current_date = start

    while current_date <= end:
        weekday = current_date.weekday()
        for schedule in (item for item in schedules if item.weekday == weekday):
            duration_minutes = int(schedule.slot_duration_minutes or 0)
            if duration_minutes <= 0 or schedule.end_time <= schedule.start_time:
                continue
            duration = timedelta(minutes=duration_minutes)
            slot_start = datetime.combine(current_date, schedule.start_time)
            period_end = datetime.combine(current_date, schedule.end_time)

            while slot_start + duration <= period_end:
                next_start = slot_start + duration
                slot, created = AppointmentSlot.objects.get_or_create(
                    doctor=doctor,
                    date=current_date,
                    start_time=slot_start.time(),
                    defaults={"end_time": next_start.time()},
                )
                if created:
                    created_count += 1
                if slot.is_available and Appointment.objects.filter(slot=slot).exclude(status__in=INACTIVE_APPOINTMENT_STATUSES).exists():
                    slot.is_available = False
                    slot.save(update_fields=["is_available"])
                slot_start = next_start

        current_date += timedelta(days=1)

    return created_count


def get_available_slots(doctor=None, specialization=None, date_from=None, date_to=None):
    today = timezone.localdate()
    from_date = _coerce_date(date_from, today) or today
    if from_date < today:
        from_date = today

    queryset = AppointmentSlot.objects.filter(is_available=True, date__gte=from_date)
    to_date = _coerce_date(date_to)
    if to_date is not None:
        queryset = queryset.filter(date__lte=to_date)
    if doctor is not None:
        queryset = queryset.filter(doctor=doctor)
    if specialization:
        queryset = queryset.filter(doctor__specialization__iexact=str(specialization))

    return queryset.select_related("doctor__user", "doctor__department").order_by("date", "start_time")


@transaction.atomic
def book_appointment(patient_user, doctor_id, slot_id, reason="", notes=""):
    if getattr(patient_user, "role", None) != User.PATIENT:
        raise ValueError("Only patients can book appointments.")
    try:
        patient = PatientProfile.objects.select_related("user").get(user=patient_user)
    except PatientProfile.DoesNotExist as exc:
        raise ValueError("Patient profile not found.") from exc

    doctor = _get_doctor(doctor_id)
    slot = _get_slot(slot_id, lock=True)

    if slot.doctor_id != doctor.pk:
        raise ValueError("Slot does not belong to the selected doctor.")
    if slot.date < timezone.localdate():
        raise ValueError("Cannot book an appointment in the past.")
    if not slot.is_available:
        raise ValueError("Slot is not available.")

    appointment = Appointment.objects.create(
        patient=patient,
        doctor=doctor,
        slot=slot,
        status=Appointment.Status.CONFIRMED,
        reason=reason or "",
        notes=notes or "",
    )
    slot.is_available = False
    slot.save(update_fields=["is_available"])

    title = "Appointment confirmed"
    patient_message = f"Your appointment with {_display_name(doctor)} on {slot.date} at {slot.start_time} is confirmed."
    doctor_message = f"New appointment booked by {_display_name(patient)} on {slot.date} at {slot.start_time}."
    _notify(getattr(patient, "user", None) or patient_user, title, patient_message, "appointment")
    _notify(doctor.user, title, doctor_message, "appointment")

    log_action(
        actor=patient_user,
        action="appointment.booked",
        target=appointment,
        patient=patient,
        metadata={
            "doctor_id": doctor.pk,
            "slot_id": slot.pk,
            "date": str(slot.date),
            "start_time": str(slot.start_time),
        },
    )
    return appointment


@transaction.atomic
def reschedule_appointment(appointment, new_slot_id, actor=None):
    appointment = Appointment.objects.select_for_update().select_related(
        "patient__user", "doctor__user", "slot"
    ).get(pk=appointment.pk)
    if appointment.status in (Appointment.Status.CANCELLED, Appointment.Status.COMPLETED, Appointment.Status.NO_SHOW):
        raise ValueError("Appointment cannot be rescheduled.")
    if (
        actor is not None
        and getattr(actor, "role", None) == User.PATIENT
        and actor.pk != getattr(getattr(appointment.patient, "user", None), "pk", None)
    ):
        raise ValueError("Only the owning patient can reschedule this appointment.")

    doctor = appointment.doctor
    if not doctor.is_accepting_patients:
        raise ValueError("Doctor is not accepting patients.")

    new_slot = _get_slot(new_slot_id, lock=True)
    if new_slot.doctor_id != doctor.pk:
        raise ValueError("Slot does not belong to the appointment doctor.")
    if new_slot.date < timezone.localdate():
        raise ValueError("Cannot reschedule an appointment to a past slot.")

    old_slot = appointment.slot
    same_slot = old_slot is not None and old_slot.pk == new_slot.pk
    if not same_slot and not new_slot.is_available:
        raise ValueError("Slot is not available.")

    if not same_slot:
        if old_slot is not None:
            old_slot.is_available = True
            old_slot.save(update_fields=["is_available"])
        new_slot.is_available = False
        new_slot.save(update_fields=["is_available"])

    appointment.slot = new_slot
    appointment.save(update_fields=["slot", "updated_at"])

    title = "Appointment rescheduled"
    message = f"Your appointment with {_display_name(doctor)} has been moved to {new_slot.date} at {new_slot.start_time}."
    _notify(getattr(appointment.patient, "user", None), title, message, "appointment")
    _notify(doctor.user, title, f"Appointment with {_display_name(appointment.patient)} moved to {new_slot.date} at {new_slot.start_time}.", "appointment")

    log_action(
        actor=actor or getattr(appointment.patient, "user", None),
        action="appointment.rescheduled",
        target=appointment,
        patient=appointment.patient,
        metadata={
            "old_slot_id": getattr(old_slot, "pk", None),
            "new_slot_id": new_slot.pk,
            "date": str(new_slot.date),
            "start_time": str(new_slot.start_time),
        },
    )
    return appointment


@transaction.atomic
def cancel_appointment(appointment, actor=None, reason=""):
    appointment = Appointment.objects.select_for_update().select_related(
        "patient__user", "doctor__user", "slot"
    ).get(pk=appointment.pk)
    if appointment.status == Appointment.Status.CANCELLED:
        return appointment

    appointment.status = Appointment.Status.CANCELLED
    appointment.cancelled_at = timezone.now()
    appointment.save(update_fields=["status", "cancelled_at", "updated_at"])

    slot = appointment.slot
    if slot is not None:
        slot.is_available = True
        slot.save(update_fields=["is_available"])

    title = "Appointment cancelled"
    message = f"Your appointment with {_display_name(appointment.doctor)} on {slot.date if slot else ''} at {slot.start_time if slot else ''} was cancelled."
    _notify(getattr(appointment.patient, "user", None), title, message, "appointment")
    _notify(appointment.doctor.user, title, f"Appointment with {_display_name(appointment.patient)} was cancelled.", "appointment")

    log_action(
        actor=actor or getattr(appointment.patient, "user", None),
        action="appointment.cancelled",
        target=appointment,
        patient=appointment.patient,
        metadata={"reason": reason or ""},
    )
    return appointment


def appointment_ics(appointment):
    return build_ics(appointment)
