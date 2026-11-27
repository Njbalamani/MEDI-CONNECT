from datetime import datetime, time, timezone
from email.utils import parseaddr
from uuid import uuid4

from django.conf import settings

STATUS_MAP = {
    "cancelled": "CANCELLED",
    "canceled": "CANCELLED",
    "confirmed": "CONFIRMED",
    "completed": "CONFIRMED",
    "pending": "TENTATIVE",
    "tentative": "TENTATIVE",
}


def _display(value):
    if value is None:
        return ""
    user = getattr(value, "user", None)
    if user is not None and user is not value:
        displayed = _display(user)
        if displayed:
            return displayed
    getter = getattr(value, "get_full_name", None)
    if callable(getter):
        displayed = str(getter() or "").strip()
        if displayed:
            return displayed
    return str(value)


def _escape(value):
    text = str(value or "")
    text = text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\\n")


def _fold(line):
    folded = []
    current = ""
    for char in str(line):
        prefix = 1 if folded else 0
        if current and len(current.encode("utf-8")) + prefix + len(char.encode("utf-8")) > 75:
            folded.append(current)
            current = char
        else:
            current += char
    if current:
        folded.append(current)
    return "\r\n ".join(folded)


def _format_datetime(date_value, time_value):
    if isinstance(time_value, datetime):
        return time_value.strftime("%Y%m%dT%H%M%SZ")
    if date_value is None:
        date_value = datetime.now(timezone.utc).date()
    if time_value is None:
        time_value = time.min
    return datetime.combine(date_value, time_value).strftime("%Y%m%dT%H%M%SZ")


def _status(appointment):
    status = getattr(appointment, "status", "")
    raw = str(getattr(status, "value", status) or "").strip().lower()
    return STATUS_MAP.get(raw, "TENTATIVE")


def _organizer():
    config = getattr(settings, "MEDICONNECT", {})
    platform_name = config.get("PLATFORM_NAME", "MediConnect")
    address = parseaddr(getattr(settings, "DEFAULT_FROM_EMAIL", "no-reply@mediconnect.local"))[1]
    return f"ORGANIZER;CN={_escape(platform_name)}:mailto:{address or 'no-reply@mediconnect.local'}"


def build_ics(appointment):
    config = getattr(settings, "MEDICONNECT", {})
    patient = getattr(appointment, "patient", None)
    doctor = getattr(appointment, "doctor", None)
    patient_name = _display(patient) or "Patient"
    doctor_name = _display(doctor) or "Doctor"
    department = getattr(doctor, "department", None)
    location = _display(department) or config.get("HOSPITAL_NAME", "MediConnect General Hospital")
    reason = getattr(appointment, "reason", None) or getattr(appointment, "notes", None)
    reason = reason or getattr(appointment, "description", None)
    description = f"Patient: {patient_name}\nDoctor: {doctor_name}"
    if reason:
        description += f"\nReason: {_display(reason)}"

    identifier = getattr(appointment, "pk", None) or getattr(appointment, "id", None) or uuid4()
    uid = getattr(appointment, "uid", None) or f"appointment-{identifier}@mediconnect.local"
    date_value = getattr(appointment, "date", None)
    start_time = getattr(appointment, "start_time", None)
    end_time = getattr(appointment, "end_time", None) or start_time

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//MediConnect//Appointment//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"DTSTAMP:{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
        f"DTSTART:{_format_datetime(date_value, start_time)}",
        f"DTEND:{_format_datetime(date_value, end_time)}",
        f"SUMMARY:{_escape(f'Appointment - {patient_name} with {doctor_name}')}",
        f"DESCRIPTION:{_escape(description)}",
        f"LOCATION:{_escape(location)}",
        _organizer(),
        f"STATUS:{_status(appointment)}",
        "TRANSP:OPAQUE",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"
