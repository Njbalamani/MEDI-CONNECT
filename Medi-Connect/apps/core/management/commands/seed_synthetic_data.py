import csv
import os
from datetime import date, time, timedelta
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.test.utils import override_settings
from django.utils import timezone

from apps.accounts.models import User
from apps.ai.models import AIConversation
from apps.appointments.models import Appointment
from apps.appointments.services import (
    book_appointment,
    generate_slots,
    get_available_slots,
)
from apps.audit.models import AuditLog
from apps.audit.services import log_action
from apps.billing.models import Invoice, Payment
from apps.billing.services import create_invoice_for_appointment
from apps.core.permissions import ADMIN, DOCTOR, PATIENT, RECEPTION
from apps.doctors.models import (
    AppointmentSlot,
    Department,
    DoctorProfile,
    DoctorSchedule,
)
from apps.doctors.services import register_doctor
from apps.notifications.models import Notification
from apps.notifications.services import create_notification
from apps.patients.models import MedicalRecord, PatientProfile
from apps.patients.services import register_patient
from apps.prescriptions.models import Prescription
from apps.prescriptions.services import create_prescription

SYNTHETIC_EMAIL_DOMAIN = "@example.com"
DEMO_PASSWORD = os.environ.get("SEED_DEMO_PASSWORD", "SyntheticDemo!2026")
CSV_PATH = Path(settings.BASE_DIR) / "data" / "synthetic_patients.csv"
REQUIRED_PATIENT_FIELDS = frozenset(
    {
        "full_name",
        "email",
        "phone",
        "blood_group",
        "date_of_birth",
        "address",
        "emergency_contact_name",
        "emergency_contact_phone",
    }
)
STAFF_USERS = (
    {
        "email": "admin.synthetic@example.com",
        "full_name": "Synthetic Admin",
        "role": ADMIN,
        "phone": "+1-555-0001",
        "is_superuser": True,
    },
    {
        "email": "reception.synthetic@example.com",
        "full_name": "Synthetic Reception",
        "role": RECEPTION,
        "phone": "+1-555-0002",
        "is_superuser": False,
    },
)
DOCTORS = (
    {
        "email": "nora.vale.doctor@example.com",
        "full_name": "Nora Vale",
        "phone": "+1-555-0201",
        "department": "General Medicine",
        "department_code": "GEN",
        "specialization": "General Medicine",
        "consultation_fee": "800.00",
        "license_number": "SYN-LIC-0001",
        "years_experience": 12,
    },
    {
        "email": "omar.frost.doctor@example.com",
        "full_name": "Omar Frost",
        "phone": "+1-555-0202",
        "department": "Cardiology",
        "department_code": "CARD",
        "specialization": "Cardiology",
        "consultation_fee": "1200.00",
        "license_number": "SYN-LIC-0002",
        "years_experience": 16,
    },
    {
        "email": "priya.shah.doctor@example.com",
        "full_name": "Priya Shah",
        "phone": "+1-555-0203",
        "department": "Dermatology",
        "department_code": "DERM",
        "specialization": "Dermatology",
        "consultation_fee": "1000.00",
        "license_number": "SYN-LIC-0003",
        "years_experience": 9,
    },
    {
        "email": "quinn.iris.doctor@example.com",
        "full_name": "Quinn Iris",
        "phone": "+1-555-0204",
        "department": "Neurology",
        "department_code": "NEURO",
        "specialization": "Neurology",
        "consultation_fee": "1500.00",
        "license_number": "SYN-LIC-0004",
        "years_experience": 18,
    },
    {
        "email": "riley.stone.doctor@example.com",
        "full_name": "Riley Stone",
        "phone": "+1-555-0205",
        "department": "Orthopedics",
        "department_code": "ORTHO",
        "specialization": "Orthopedics",
        "consultation_fee": "1100.00",
        "license_number": "SYN-LIC-0005",
        "years_experience": 14,
    },
    {
        "email": "sana.blossom.doctor@example.com",
        "full_name": "Sana Blossom",
        "phone": "+1-555-0206",
        "department": "Pediatrics",
        "department_code": "PED",
        "specialization": "Pediatrics",
        "consultation_fee": "900.00",
        "license_number": "SYN-LIC-0006",
        "years_experience": 11,
    },
)
SCHEDULE_START = time(9, 0)
SCHEDULE_END = time(17, 0)
SCHEDULE_DURATION_MINUTES = 30
APPOINTMENT_REASONS = (
    "Synthetic routine consultation",
    "Synthetic follow-up consultation",
    "Synthetic preventive health review",
    "Synthetic appointment for demo workflow",
)
PRESCRIPTION_ITEMS = (
    {
        "medicine_name": "Synthetic Tablet",
        "dosage": "1 tablet",
        "frequency": "once daily",
        "duration_days": 5,
        "instructions": "Demonstration item only; not medical advice.",
    },
    {
        "medicine_name": "Synthetic Oral Solution",
        "dosage": "5 mL",
        "frequency": "twice daily",
        "duration_days": 3,
        "instructions": "Demonstration item only; not medical advice.",
    },
)


class Command(BaseCommand):
    help = "Create deterministic synthetic demo data for MediConnect."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Delete existing domain data before creating synthetic demo data.",
        )

    @staticmethod
    def _split_name(full_name):
        parts = str(full_name or "").strip().split(None, 1)
        return parts[0] if parts else "", parts[1] if len(parts) > 1 else ""

    @staticmethod
    def _next_patient_id():
        number = PatientProfile.objects.count() + 1
        while PatientProfile.objects.filter(patient_id=f"PT-{number:06d}").exists():
            number += 1
        return f"PT-{number:06d}"

    @staticmethod
    def _next_doctor_id():
        number = DoctorProfile.objects.count() + 1
        while DoctorProfile.objects.filter(doctor_id=f"DR-{number:06d}").exists():
            number += 1
        return f"DR-{number:06d}"

    def _validate_synthetic_email(self, value, context):
        email = str(value or "").strip().lower()
        if not email.endswith(SYNTHETIC_EMAIL_DOMAIN):
            raise CommandError(f"Synthetic {context} must use an {SYNTHETIC_EMAIL_DOMAIN} email address.")
        return email

    def _parse_date(self, value, field, line):
        raw_value = str(value or "").strip()
        if not raw_value:
            return None
        try:
            return date.fromisoformat(raw_value)
        except ValueError as exc:
            raise CommandError(f"Invalid {field} at CSV line {line}: {raw_value}") from exc

    @staticmethod
    def _notify_once(user, title, body, category, related_url):
        if Notification.objects.filter(recipient=user, title=title, body=body).exists():
            return None
        return create_notification(
            user,
            title,
            body,
            category=category,
            related_url=related_url,
            email=False,
        )

    def _load_patient_rows(self):
        if not CSV_PATH.exists():
            raise CommandError(f"Synthetic patient CSV not found: {CSV_PATH}")

        rows = []
        with CSV_PATH.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            missing = REQUIRED_PATIENT_FIELDS.difference(reader.fieldnames or [])
            if missing:
                raise CommandError(f"Synthetic patient CSV is missing columns: {', '.join(sorted(missing))}")
            for line, row in enumerate(reader, start=2):
                full_name = str(row.get("full_name") or "").strip()
                if not full_name:
                    raise CommandError(f"Missing full_name at CSV line {line}.")
                rows.append(
                    {
                        "full_name": full_name,
                        "email": self._validate_synthetic_email(row.get("email"), f"patient email at CSV line {line}"),
                        "phone": str(row.get("phone") or "").strip(),
                        "blood_group": str(row.get("blood_group") or "").strip(),
                        "date_of_birth": self._parse_date(row.get("date_of_birth"), "date_of_birth", line),
                        "address": str(row.get("address") or "").strip(),
                        "emergency_contact_name": str(row.get("emergency_contact_name") or "").strip(),
                        "emergency_contact_phone": str(row.get("emergency_contact_phone") or "").strip(),
                    }
                )

        if not rows:
            raise CommandError("Synthetic patient CSV contains no patient rows.")
        return rows

    def _reset_domain_data(self):
        Payment.objects.all().delete()
        Invoice.objects.all().delete()
        Prescription.objects.all().delete()
        MedicalRecord.objects.all().delete()
        AuditLog.objects.all().delete()
        Notification.objects.all().delete()
        AIConversation.objects.all().delete()
        Appointment.objects.all().delete()
        AppointmentSlot.objects.all().delete()
        DoctorSchedule.objects.all().delete()
        PatientProfile.objects.all().delete()
        DoctorProfile.objects.all().delete()
        Department.objects.all().delete()
        User.objects.all().delete()

    def _seed_staff(self):
        admin_user = None
        reception_user = None
        for item in STAFF_USERS:
            email = self._validate_synthetic_email(item["email"], "staff email")
            first_name, last_name = self._split_name(item["full_name"])
            user = User.objects.filter(email__iexact=email).first()
            if user is None:
                if item["is_superuser"]:
                    user = User.objects.create_superuser(
                        email=email,
                        password=DEMO_PASSWORD,
                        first_name=first_name,
                        last_name=last_name,
                        role=item["role"],
                        phone=item["phone"],
                        is_verified=True,
                    )
                else:
                    user = User.objects.create_user(
                        email=email,
                        password=DEMO_PASSWORD,
                        first_name=first_name,
                        last_name=last_name,
                        role=item["role"],
                        phone=item["phone"],
                        is_staff=True,
                        is_verified=True,
                    )
            else:
                if user.role != item["role"]:
                    raise CommandError(f"Existing user {email} does not have the expected synthetic role.")
                updates = []
                if not user.is_staff:
                    user.is_staff = True
                    updates.append("is_staff")
                if item["is_superuser"] and not user.is_superuser:
                    user.is_superuser = True
                    updates.append("is_superuser")
                if updates:
                    user.save(update_fields=updates)

            self._notify_once(
                user,
                "Synthetic staff account",
                "This account contains synthetic demonstration data only.",
                "system",
                "/dashboard/admin/" if item["is_superuser"] else "/dashboard/",
            )
            if item["role"] == ADMIN:
                admin_user = user
            else:
                reception_user = user
        return admin_user, reception_user

    def _seed_patients(self):
        profiles = []
        for row in self._load_patient_rows():
            user = User.objects.filter(email__iexact=row["email"]).first()
            if user is None:
                user = register_patient(
                    email=row["email"],
                    password=DEMO_PASSWORD,
                    full_name=row["full_name"],
                    phone=row["phone"],
                    date_of_birth=row["date_of_birth"],
                    address=row["address"],
                    blood_group=row["blood_group"],
                    emergency_contact_name=row["emergency_contact_name"],
                    emergency_contact_phone=row["emergency_contact_phone"],
                    is_verified=True,
                )
            else:
                if user.role != PATIENT:
                    raise CommandError(f"Existing user {row['email']} does not have the patient role.")
                user_updates = []
                for field_name, value in (
                    ("phone", row["phone"]),
                    ("date_of_birth", row["date_of_birth"]),
                    ("address", row["address"]),
                ):
                    if value and not getattr(user, field_name):
                        setattr(user, field_name, value)
                        user_updates.append(field_name)
                if user_updates:
                    user.save(update_fields=user_updates)
                PatientProfile.objects.get_or_create(
                    user=user,
                    defaults={
                        "patient_id": self._next_patient_id(),
                        "blood_group": row["blood_group"],
                        "emergency_contact_name": row["emergency_contact_name"],
                        "emergency_contact_phone": row["emergency_contact_phone"],
                    },
                )

            profile = PatientProfile.objects.select_related("user").get(user=user)
            profiles.append(profile)
            self._notify_once(
                user,
                "Synthetic patient account",
                "This patient record was generated from synthetic demonstration data.",
                "general",
                "/dashboard/patient/",
            )
        return profiles

    def _seed_doctors(self):
        doctors = []
        for item in DOCTORS:
            email = self._validate_synthetic_email(item["email"], "doctor email")
            department, _created = Department.objects.get_or_create(
                name=item["department"],
                code=item["department_code"],
                defaults={"description": "Synthetic department for demonstration only."},
            )
            user = User.objects.filter(email__iexact=email).first()
            if user is None:
                user = register_doctor(
                    email=email,
                    password=DEMO_PASSWORD,
                    full_name=item["full_name"],
                    department=department,
                    specialization=item["specialization"],
                    consultation_fee=Decimal(item["consultation_fee"]),
                    license_number=item["license_number"],
                    years_experience=item["years_experience"],
                    bio="Synthetic doctor profile for demonstration only.",
                    is_accepting_patients=True,
                    is_verified=True,
                    phone=item["phone"],
                )
            else:
                if user.role != DOCTOR:
                    raise CommandError(f"Existing user {email} does not have the doctor role.")
                DoctorProfile.objects.get_or_create(
                    user=user,
                    defaults={
                        "doctor_id": self._next_doctor_id(),
                        "department": department,
                        "specialization": item["specialization"],
                        "license_number": item["license_number"],
                        "consultation_fee": Decimal(item["consultation_fee"]),
                        "years_experience": item["years_experience"],
                        "bio": "Synthetic doctor profile for demonstration only.",
                        "is_accepting_patients": True,
                    },
                )

            doctor = DoctorProfile.objects.select_related("user", "department").get(user=user)
            if department.head_id is None:
                department.head = doctor.user
                department.save(update_fields=["head"])
            doctors.append(doctor)
            self._notify_once(
                user,
                "Synthetic doctor account",
                "This doctor profile and schedule contain synthetic demonstration data only.",
                "appointment",
                "/dashboard/doctor/",
            )
        return doctors

    def _seed_schedules(self, doctors):
        for doctor in doctors:
            for weekday in range(7):
                DoctorSchedule.objects.get_or_create(
                    doctor=doctor,
                    weekday=weekday,
                    start_time=SCHEDULE_START,
                    defaults={
                        "end_time": SCHEDULE_END,
                        "slot_duration_minutes": SCHEDULE_DURATION_MINUTES,
                        "is_active": True,
                    },
                )

    def _generate_slots(self, doctors):
        today = timezone.localdate()
        config = getattr(settings, "MEDICONNECT", {})
        horizon_days = int(config.get("APPOINTMENT_HORIZON_DAYS", 30))
        generated = 0
        for doctor in doctors:
            generated += generate_slots(doctor, today, today + timedelta(days=horizon_days))
        return generated

    def _book_appointments(self, profiles, doctors):
        today = timezone.localdate()
        config = getattr(settings, "MEDICONNECT", {})
        horizon_days = int(config.get("APPOINTMENT_HORIZON_DAYS", 30))
        end_date = today + timedelta(days=horizon_days)
        appointments = []

        for index, patient in enumerate(profiles[:6]):
            doctor = doctors[index % len(doctors)]
            if Appointment.objects.filter(patient=patient, doctor=doctor).exists():
                continue
            slot = get_available_slots(doctor=doctor, date_from=today, date_to=end_date).first()
            if slot is None:
                continue
            try:
                appointment = book_appointment(
                    patient.user,
                    doctor_id=doctor.pk,
                    slot_id=slot.pk,
                    reason=APPOINTMENT_REASONS[index % len(APPOINTMENT_REASONS)],
                    notes="Synthetic appointment generated by seed_synthetic_data.",
                )
            except (ValueError, DjangoValidationError) as exc:
                raise CommandError(f"Unable to create synthetic appointment: {exc}") from exc
            appointments.append(appointment)
        return appointments

    def _seed_clinical_and_billing(self, appointments):
        for appointment in appointments:
            if not Prescription.objects.filter(appointment=appointment).exists():
                create_prescription(
                    doctor_user=appointment.doctor.user,
                    patient_id=appointment.patient_id,
                    items=PRESCRIPTION_ITEMS,
                    clinical_summary="Synthetic consultation summary for demonstration only.",
                    appointment_id=appointment.pk,
                    follow_up_date=appointment.slot.date + timedelta(days=14),
                )
            if not Invoice.objects.filter(appointment=appointment).exists():
                create_invoice_for_appointment(
                    appointment,
                    tax_amount=Decimal("0.00"),
                    discount_amount=Decimal("0.00"),
                )

    def _write_seed_records(self, profiles, doctors, appointments, admin_user):
        for profile in profiles[:3]:
            self._notify_once(
                profile.user,
                "Synthetic demo data ready",
                "A synthetic medical profile and appointment workflow are available for review.",
                "system",
                "/dashboard/patient/",
            )
            if not AuditLog.objects.filter(
                actor=admin_user,
                action="demo.patient_seeded",
                patient=profile,
            ).exists():
                log_action(
                    actor=admin_user,
                    action="demo.patient_seeded",
                    target=profile,
                    patient=profile,
                    metadata={"source": "data/synthetic_patients.csv"},
                )
        for doctor in doctors:
            self._notify_once(
                doctor.user,
                "Synthetic schedule ready",
                "Weekday schedules and generated slots are available for demonstration.",
                "appointment",
                "/dashboard/doctor/",
            )
            if not AuditLog.objects.filter(
                actor=admin_user,
                action="demo.doctor_seeded",
                target_model="doctors.doctorprofile",
                target_id=doctor.pk,
            ).exists():
                log_action(
                    actor=admin_user,
                    action="demo.doctor_seeded",
                    target=doctor,
                    metadata={"source": "deterministic_synthetic_doctor_names"},
                )
        if not AuditLog.objects.filter(
            actor=admin_user,
            action="demo.seed_completed",
            metadata__synthetic_only=True,
        ).exists():
            log_action(
                actor=admin_user,
                action="demo.seed_completed",
                target=appointments[0] if appointments else None,
                metadata={
                    "patients": len(profiles),
                    "doctors": len(doctors),
                    "appointments": len(appointments),
                    "synthetic_only": True,
                },
            )

    @transaction.atomic
    def handle(self, *args, **options):
        with override_settings(
            CELERY_TASK_ALWAYS_EAGER=True,
            EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        ):
            if options["reset"]:
                self._reset_domain_data()

            admin_user, _reception_user = self._seed_staff()
            profiles = self._seed_patients()
            doctors = self._seed_doctors()
            self._seed_schedules(doctors)
            generated_slots = self._generate_slots(doctors)
            appointments = self._book_appointments(profiles, doctors)
            self._seed_clinical_and_billing(appointments)
            self._write_seed_records(profiles, doctors, appointments, admin_user)

        self.stdout.write(
            self.style.SUCCESS(
                "Synthetic seed complete: "
                f"{len(profiles)} patients, "
                f"{len(doctors)} doctors, "
                f"{DoctorSchedule.objects.count()} schedules, "
                f"{generated_slots} slots generated, "
                f"{len(appointments)} appointments, "
                f"{Prescription.objects.count()} prescriptions, "
                f"{Invoice.objects.count()} invoices, "
                f"{Notification.objects.count()} notifications, "
                f"{AuditLog.objects.count()} audit logs."
            )
        )
