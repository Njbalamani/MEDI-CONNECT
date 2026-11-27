import atexit
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import time, timedelta
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.template.loader import get_template
from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from apps.appointments.models import Appointment
from apps.appointments.services import book_appointment, generate_slots, get_available_slots
from apps.audit.models import AuditLog
from apps.billing.models import Invoice, Payment
from apps.billing.services import create_invoice_for_appointment, generate_receipt_pdf
from apps.core.validators import validate_document
from apps.doctors.models import Department, DoctorSchedule
from apps.doctors.services import register_doctor
from apps.notifications.models import Notification
from apps.patients.models import MedicalRecord, PatientProfile
from apps.patients.services import register_patient
from apps.prescriptions.models import Prescription
from apps.prescriptions.services import create_prescription

PASSWORD = "StrongPass123!"
TEST_MEDIA_ROOT = tempfile.mkdtemp(prefix="mediconnect-tests-")
atexit.register(shutil.rmtree, TEST_MEDIA_ROOT, True)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    CELERY_TASK_ALWAYS_EAGER=True,
    CELERY_TASK_EAGER_PROPAGATES=False,
    MEDIA_ROOT=TEST_MEDIA_ROOT,
)
class MediConnectTestBase(APITestCase):
    def setUp(self):
        cache.clear()

    def create_user(self, email, role, **extra):
        defaults = {
            "first_name": "Test",
            "last_name": "User",
            "is_verified": True,
        }
        defaults.update(extra)
        return self.user_model.objects.create_user(email, PASSWORD, role=role, **defaults)

    @property
    def user_model(self):
        from apps.accounts.models import User

        return User

    def create_patient(self, email="patient@example.com", full_name="Test Patient"):
        return register_patient(email=email, password=PASSWORD, full_name=full_name, blood_group="O+")

    def create_department(self, name="General Medicine", code="GM"):
        return Department.objects.create(name=name, code=code, description="General care department")

    def create_doctor(
        self,
        email="doctor@example.com",
        department=None,
        license_number="LIC-1001",
        full_name="Test Doctor",
    ):
        department = department or self.create_department()
        return register_doctor(
            email=email,
            password=PASSWORD,
            department=department.pk,
            specialization="General Medicine",
            consultation_fee=Decimal("500.00"),
            license_number=license_number,
            years_experience=8,
            full_name=full_name,
        )

    def create_schedule_and_slots(self, doctor, weekday=0):
        schedule, _created = DoctorSchedule.objects.get_or_create(
            doctor=doctor,
            weekday=weekday,
            start_time=time(9, 0),
            defaults={
                "end_time": time(10, 0),
                "slot_duration_minutes": 30,
                "is_active": True,
            },
        )
        target_date = timezone.localdate()
        while target_date.weekday() != weekday:
            target_date += timedelta(days=1)
        generate_slots(doctor, target_date, target_date)
        slots = list(get_available_slots(doctor=doctor, date_from=target_date, date_to=target_date))
        return schedule, slots

    def book_first_slot(self, patient_user, doctor, reason="Consultation"):
        _schedule, slots = self.create_schedule_and_slots(doctor)
        return book_appointment(patient_user, doctor.pk, slots[0].pk, reason=reason)


class PublicAndWebTests(MediConnectTestBase):
    def test_health_endpoint_returns_ok(self):
        response = self.client.get(reverse("health"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()["status"], "ok")

    def test_landing_page_renders(self):
        response = self.client.get(reverse("landing"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertContains(response, "MediConnect")

    def test_dashboard_requires_authentication(self):
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, status.HTTP_302_FOUND)
        self.assertIn(reverse("login_view"), response["Location"])

    def test_booking_page_uses_selected_doctor_context(self):
        patient = self.create_patient()
        doctor_user = self.create_doctor()
        self.client.force_login(patient)
        response = self.client.get(reverse("appointment_book", args=[doctor_user.doctor_profile.pk]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.context["doctor_id"], doctor_user.doctor_profile.pk)


class AuthenticationTests(MediConnectTestBase):
    def test_patient_registration_api_creates_user_and_profile(self):
        response = self.client.post(
            reverse("auth-register-patient"),
            {
                "email": "new.patient@example.com",
                "password": PASSWORD,
                "full_name": "New Patient",
                "phone": "9876500001",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["role"], "patient")
        self.assertTrue(PatientProfile.objects.filter(user__email="new.patient@example.com").exists())

    def test_doctor_registration_api_creates_doctor_profile(self):
        department = self.create_department()
        response = self.client.post(
            reverse("auth-register-doctor"),
            {
                "email": "new.doctor@example.com",
                "password": PASSWORD,
                "full_name": "New Doctor",
                "department": department.pk,
                "specialization": "Cardiology",
                "license_number": "LIC-2001",
                "consultation_fee": "750.00",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["role"], "doctor")
        self.assertTrue(response.wsgi_request.user.is_anonymous)

    def test_login_returns_token_and_me_returns_profile(self):
        patient = self.create_patient()
        response = self.client.post(
            reverse("auth-login"),
            {"email": patient.email, "password": PASSWORD},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("token", response.data)

        self.client.credentials(HTTP_AUTHORIZATION=f"Token {response.data['token']}")
        me_response = self.client.get(reverse("me"))
        self.assertEqual(me_response.status_code, status.HTTP_200_OK)
        self.assertIn("patient_profile", me_response.data)


class AppointmentTests(MediConnectTestBase):
    def setUp(self):
        super().setUp()
        self.patient = self.create_patient()
        self.doctor = self.create_doctor()

    def test_booking_marks_slot_unavailable_and_creates_audit_and_notifications(self):
        _schedule, slots = self.create_schedule_and_slots(self.doctor.doctor_profile)
        self.client.force_authenticate(self.patient)
        response = self.client.post(
            reverse("appointment-list"),
            {"doctor_id": self.doctor.doctor_profile.pk, "slot_id": slots[0].pk, "reason": "Fever"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        slots[0].refresh_from_db()
        self.assertFalse(slots[0].is_available)
        self.assertEqual(Appointment.objects.count(), 1)

        booking_log = AuditLog.objects.get(action="appointment.booked")
        self.assertEqual(booking_log.target_model, "appointments.appointment")
        self.assertEqual(booking_log.target_id, Appointment.objects.first().pk)
        self.assertTrue(Notification.objects.filter(recipient=self.patient).exists())
        self.assertTrue(
            Notification.objects.filter(recipient=self.doctor, category="appointment").exists()
        )

    def test_slot_cannot_be_booked_twice(self):
        _schedule, slots = self.create_schedule_and_slots(self.doctor.doctor_profile)
        book_appointment(self.patient, self.doctor.doctor_profile.pk, slots[0].pk)
        self.client.force_authenticate(self.patient)
        response = self.client.post(
            reverse("appointment-list"),
            {"doctor_id": self.doctor.doctor_profile.pk, "slot_id": slots[0].pk},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(Appointment.objects.count(), 1)

    def test_slot_from_another_doctor_is_rejected(self):
        other_user = self.create_doctor(
            email="other.doctor@example.com",
            department=self.create_department("Dermatology", "DERM"),
            license_number="LIC-1002",
        )
        _schedule, slots = self.create_schedule_and_slots(other_user.doctor_profile)
        self.client.force_authenticate(self.patient)
        response = self.client.post(
            reverse("appointment-list"),
            {"doctor_id": self.doctor.doctor_profile.pk, "slot_id": slots[0].pk},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_doctor_cannot_book_appointment(self):
        _schedule, slots = self.create_schedule_and_slots(self.doctor.doctor_profile)
        self.client.force_authenticate(self.doctor)
        response = self.client.post(
            reverse("appointment-list"),
            {"doctor_id": self.doctor.doctor_profile.pk, "slot_id": slots[0].pk},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_reschedule_frees_old_slot_and_occupies_new_slot(self):
        appointment = self.book_first_slot(self.patient, self.doctor.doctor_profile)
        old_slot = appointment.slot
        _schedule, slots = self.create_schedule_and_slots(self.doctor.doctor_profile)
        new_slot = slots[0]

        self.client.force_authenticate(self.patient)
        response = self.client.post(
            reverse("appointment-reschedule", args=[appointment.pk]),
            {"slot_id": new_slot.pk},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        old_slot.refresh_from_db()
        new_slot.refresh_from_db()
        self.assertTrue(old_slot.is_available)
        self.assertFalse(new_slot.is_available)

    def test_cancel_frees_slot(self):
        appointment = self.book_first_slot(self.patient, self.doctor.doctor_profile)
        slot = appointment.slot

        self.client.force_authenticate(self.patient)
        response = self.client.post(
            reverse("appointment-cancel", args=[appointment.pk]),
            {"reason": "Personal reasons"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        slot.refresh_from_db()
        appointment.refresh_from_db()
        self.assertTrue(slot.is_available)
        self.assertEqual(appointment.status, Appointment.Status.CANCELLED)

    def test_calendar_endpoint_returns_ics(self):
        appointment = self.book_first_slot(self.patient, self.doctor.doctor_profile)
        self.client.force_authenticate(self.patient)
        response = self.client.get(reverse("appointment-calendar", args=[appointment.pk]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.content.startswith(b"BEGIN:VCALENDAR"))

    def test_patient_cannot_view_another_patients_appointment(self):
        appointment = self.book_first_slot(self.patient, self.doctor.doctor_profile)
        other_patient = self.create_patient("other.patient@example.com", "Other Patient")
        self.client.force_authenticate(other_patient)
        response = self.client.get(reverse("appointment-detail", args=[appointment.pk]))
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_doctor_sees_only_own_appointments(self):
        appointment = self.book_first_slot(self.patient, self.doctor.doctor_profile)
        self.client.force_authenticate(self.doctor)
        response = self.client.get(reverse("appointment-list"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        ids = [item["id"] for item in response.data["results"]]
        self.assertIn(appointment.pk, ids)

    def test_available_slots_endpoint_returns_real_slots(self):
        _schedule, slots = self.create_schedule_and_slots(self.doctor.doctor_profile)
        self.client.force_authenticate(self.patient)
        response = self.client.get(
            reverse("doctor-available-slots", args=[self.doctor.doctor_profile.pk])
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        returned_ids = [item["id"] for item in response.data["results"]]
        self.assertTrue(all(slot.pk in returned_ids for slot in slots))


class ScheduleAndAccessTests(MediConnectTestBase):
    def setUp(self):
        super().setUp()
        self.patient = self.create_patient()
        self.doctor = self.create_doctor()
        self.admin = self.create_user("admin@example.com", "admin", is_staff=True, is_superuser=True)

    def test_doctor_can_add_own_schedule_but_patient_cannot(self):
        doctor = self.doctor.doctor_profile
        payload = {
            "weekday": 0,
            "start_time": "09:00:00",
            "end_time": "17:00:00",
            "slot_duration_minutes": 30,
            "is_active": True,
        }
        self.client.force_authenticate(self.doctor)
        response = self.client.post(reverse("doctor-schedule", args=[doctor.pk]), payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        self.client.force_authenticate(self.patient)
        denied = self.client.post(reverse("doctor-schedule", args=[doctor.pk]), payload, format="json")
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

    def test_patient_me_endpoint_returns_own_profile(self):
        self.client.force_authenticate(self.patient)
        response = self.client.get(reverse("patient-me"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["user"]["id"], self.patient.pk)

    def test_patient_cannot_list_all_patient_profiles(self):
        self.client.force_authenticate(self.patient)
        response = self.client.get(reverse("patient-list"))
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_reception_can_list_patient_profiles(self):
        reception = self.create_user("reception@example.com", "reception")
        self.client.force_authenticate(reception)
        response = self.client.get(reverse("patient-list"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertGreaterEqual(len(response.data["results"]), 1)

    def test_audit_logs_are_admin_only(self):
        self.client.force_authenticate(self.patient)
        denied = self.client.get(reverse("auditlog-list"))
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(self.admin)
        allowed = self.client.get(reverse("auditlog-list"))
        self.assertEqual(allowed.status_code, status.HTTP_200_OK)

    def test_reports_overview_is_admin_only(self):
        self.client.force_authenticate(self.patient)
        denied = self.client.get(reverse("reports-overview"))
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(self.admin)
        allowed = self.client.get(reverse("reports-overview"))
        self.assertEqual(allowed.status_code, status.HTTP_200_OK)
        self.assertIn("revenue", allowed.data)


class ClinicalRecordTests(MediConnectTestBase):
    def setUp(self):
        super().setUp()
        self.patient = self.create_patient()
        self.doctor = self.create_doctor()
        self.appointment = self.book_first_slot(self.patient, self.doctor.doctor_profile)

    def test_patient_can_create_own_medical_record(self):
        self.client.force_authenticate(self.patient)
        response = self.client.post(
            reverse("medicalrecord-list"),
            {
                "patient_id": self.patient.patient_profile.pk,
                "title": "Blood test",
                "record_type": "lab_report",
                "description": "Routine report",
                "record_date": timezone.localdate().isoformat(),
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(MedicalRecord.objects.count(), 1)

    def test_patient_cannot_create_record_for_someone_else(self):
        other_patient = self.create_patient("another@example.com", "Another Patient")
        self.client.force_authenticate(self.patient)
        response = self.client.post(
            reverse("medicalrecord-list"),
            {
                "patient_id": other_patient.patient_profile.pk,
                "title": "Private report",
                "record_type": "lab_report",
                "description": "Should be blocked",
                "record_date": timezone.localdate().isoformat(),
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_document_validator_rejects_executable_uploads(self):
        upload = SimpleUploadedFile("payload.exe", b"MZ", content_type="application/octet-stream")
        with self.assertRaises(DjangoValidationError):
            validate_document(upload)

    def test_document_validator_rejects_content_extension_mismatch(self):
        upload = SimpleUploadedFile("report.pdf", b"MZ malware payload", content_type="application/pdf")
        with self.assertRaises(DjangoValidationError):
            validate_document(upload)

    def test_document_validator_accepts_matching_pdf_signature(self):
        upload = SimpleUploadedFile("report.pdf", b"%PDF-1.4\nSynthetic report", content_type="application/pdf")
        validate_document(upload)

    def test_only_doctors_can_create_prescriptions_via_api(self):
        items = [{"medicine_name": "Paracetamol", "dosage": "500 mg", "frequency": "As needed"}]
        self.client.force_authenticate(self.patient)
        denied = self.client.post(
            reverse("prescription-list"),
            {"patient_id": self.patient.patient_profile.pk, "items": items},
            format="json",
        )
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(self.doctor)
        allowed = self.client.post(
            reverse("prescription-list"),
            {
                "patient_id": self.patient.patient_profile.pk,
                "appointment_id": self.appointment.pk,
                "clinical_summary": "General consultation",
                "items": items,
            },
            format="json",
        )
        self.assertEqual(allowed.status_code, status.HTTP_201_CREATED)
        self.assertEqual(Prescription.objects.count(), 1)

    def test_prescription_pdf_endpoint_returns_pdf(self):
        prescription = create_prescription(
            self.doctor,
            patient_id=self.patient.patient_profile.pk,
            items=[{"medicine_name": "Paracetamol", "dosage": "500 mg"}],
            appointment_id=self.appointment.pk,
        )
        self.client.force_authenticate(self.patient)
        response = self.client.get(reverse("prescription-pdf", args=[prescription.pk]))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        content = b"".join(response.streaming_content)
        self.assertTrue(content.startswith(b"%PDF"))


class BillingTests(MediConnectTestBase):
    def setUp(self):
        super().setUp()
        self.patient = self.create_patient()
        self.doctor = self.create_doctor()
        self.appointment = self.book_first_slot(self.patient, self.doctor.doctor_profile)
        self.invoice = create_invoice_for_appointment(self.appointment)

    def test_test_mode_order_and_verification_mark_invoice_paid(self):
        self.client.force_authenticate(self.patient)
        order_response = self.client.post(reverse("invoice-pay", args=[self.invoice.pk]), {}, format="json")
        self.assertEqual(order_response.status_code, status.HTTP_200_OK)
        self.assertTrue(order_response.data["test_mode"])
        self.assertTrue(order_response.data["order_id"])

        verify_response = self.client.post(
            reverse("invoice-verify", args=[self.invoice.pk]),
            {
                "razorpay_order_id": order_response.data["order_id"],
                "razorpay_payment_id": "pay_test_123456",
                "method": "test",
            },
            format="json",
        )
        self.assertEqual(verify_response.status_code, status.HTTP_200_OK)
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.status, Invoice.Status.PAID)
        self.assertTrue(Payment.objects.filter(status=Payment.Status.CAPTURED).exists())

    def test_patient_sees_only_own_invoice(self):
        other_patient = self.create_patient("billing.other@example.com", "Billing Other")
        self.client.force_authenticate(other_patient)
        response = self.client.get(reverse("invoice-list"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["results"], [])

    def test_receipt_pdf_is_generated(self):
        content = generate_receipt_pdf(self.invoice)
        self.assertTrue(content.startswith(b"%PDF"))


class NotificationAndAITests(MediConnectTestBase):
    def setUp(self):
        super().setUp()
        self.patient = self.create_patient()
        self.admin = self.create_user("admin@example.com", "admin", is_staff=True, is_superuser=True)

    def test_notifications_are_scoped_to_recipient_and_can_be_marked_read(self):
        notification = Notification.objects.create(
            recipient=self.patient,
            title="Test notice",
            body="Synthetic notification body",
            category="general",
        )
        Notification.objects.create(
            recipient=self.admin,
            title="Admin notice",
            body="Should not be visible",
            category="general",
        )
        self.client.force_authenticate(self.patient)
        response = self.client.get(reverse("notification-list"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual([item["id"] for item in response.data["results"]], [notification.pk])

        mark_response = self.client.post(reverse("notification-mark-read", args=[notification.pk]), {}, format="json")
        self.assertEqual(mark_response.status_code, status.HTTP_200_OK)
        notification.refresh_from_db()
        self.assertTrue(notification.is_read)

    def test_ai_general_information_includes_disclaimer(self):
        self.client.force_authenticate(self.patient)
        response = self.client.post(
            reverse("ai-assistant"),
            {"message": "What is a fever?"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("General information only", response.data["response"])

    def test_ai_refuses_personal_diagnosis_requests(self):
        self.client.force_authenticate(self.patient)
        response = self.client.post(
            reverse("ai-assistant"),
            {"message": "I have chest pain. Do I have heart disease?"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("cannot diagnose", response.data["response"])


class ConfigurationTests(SimpleTestCase):
    def run_python(self, code, **environment):
        env = os.environ.copy()
        env.update(environment)
        return subprocess.run(
            [sys.executable, "-c", code],
            cwd=Path(settings.BASE_DIR),
            env=env,
            capture_output=True,
            text=True,
        )

    def test_production_settings_require_secret_key(self):
        missing = self.run_python("import mediconnect.settings", DEBUG="false", DJANGO_SECRET_KEY="")
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("DJANGO_SECRET_KEY must be set", missing.stderr)
        present = self.run_python(
            "import mediconnect.settings",
            DEBUG="false",
            DJANGO_SECRET_KEY="test-secret-for-verification",
        )
        self.assertEqual(present.returncode, 0, msg=present.stderr)

    def test_seed_password_can_be_overridden(self):
        result = self.run_python(
            "import django; django.setup(); from apps.core.management.commands.seed_synthetic_data import DEMO_PASSWORD; print(DEMO_PASSWORD)",
            SEED_DEMO_PASSWORD="SeedOverride!2026",
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)
        self.assertEqual(result.stdout.strip(), "SeedOverride!2026")


class WebSmokeTests(MediConnectTestBase):
    def assert_pages_render(self, url_names):
        for name, args in url_names:
            response = self.client.get(reverse(name, args=args))
            self.assertEqual(response.status_code, status.HTTP_200_OK, msg=name)

    def test_all_templates_compile(self):
        template_dir = Path(settings.TEMPLATES[0]["DIRS"][0])
        for template_path in sorted(template_dir.rglob("*.html")):
            get_template(template_path.relative_to(template_dir).as_posix())

    def test_public_pages_render(self):
        self.assert_pages_render(
            [
                ("landing", ()),
                ("health", ()),
                ("schema", ()),
                ("swagger-ui", ()),
                ("redoc", ()),
                ("register_patient", ()),
                ("register_doctor", ()),
            ]
        )

    def test_patient_pages_render(self):
        patient = self.create_patient()
        doctor = self.create_doctor()
        appointment = self.book_first_slot(patient, doctor.doctor_profile)
        prescription = create_prescription(
            doctor,
            patient_id=patient.patient_profile.pk,
            items=[{"medicine_name": "Synthetic Tablet", "dosage": "1 tablet"}],
            appointment_id=appointment.pk,
        )
        invoice = create_invoice_for_appointment(appointment)
        Notification.objects.create(
            recipient=patient,
            title="Synthetic notice",
            body="Web smoke test notification",
            category="general",
        )
        self.client.force_login(patient)
        self.assert_pages_render(
            [
                ("patient_dashboard", ()),
                ("doctor_list", ()),
                ("doctor_detail", (doctor.doctor_profile.pk,)),
                ("appointment_book", ()),
                ("appointment_list", ()),
                ("appointment_detail", (appointment.pk,)),
                ("appointment_ics", (appointment.pk,)),
                ("prescription_list", ()),
                ("prescription_detail", (prescription.pk,)),
                ("prescription_pdf", (prescription.pk,)),
                ("invoice_list", ()),
                ("invoice_detail", (invoice.pk,)),
                ("invoice_receipt", (invoice.pk,)),
                ("medical_records", ()),
                ("ai_assistant", ()),
                ("notification_list", ()),
            ]
        )

    def test_doctor_pages_render(self):
        patient = self.create_patient()
        doctor = self.create_doctor()
        appointment = self.book_first_slot(patient, doctor.doctor_profile)
        self.client.force_login(doctor)
        self.assert_pages_render(
            [
                ("doctor_dashboard", ()),
                ("doctor_list", ()),
                ("doctor_detail", (doctor.doctor_profile.pk,)),
                ("doctor_schedule", ()),
                ("appointment_list", ()),
                ("appointment_detail", (appointment.pk,)),
                ("prescription_list", ()),
                ("medical_records", ()),
                ("ai_assistant", ()),
                ("notification_list", ()),
            ]
        )

    def test_admin_pages_render(self):
        admin = self.create_user(
            "admin@example.com",
            "admin",
            first_name="Admin",
            last_name="User",
            is_staff=True,
            is_superuser=True,
        )
        self.create_patient()
        self.create_doctor()
        self.client.force_login(admin)
        self.assert_pages_render(
            [
                ("admin_dashboard", ()),
                ("doctor_list", ()),
                ("appointment_list", ()),
                ("invoice_list", ()),
                ("medical_records", ()),
                ("notification_list", ()),
            ]
        )
