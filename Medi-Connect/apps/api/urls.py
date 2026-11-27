from django.urls import path
from rest_framework.routers import DefaultRouter

from .views import (
    AIAssistantView,
    AppointmentViewSet,
    AuditLogViewSet,
    DepartmentViewSet,
    DoctorViewSet,
    InvoiceViewSet,
    MeView,
    MedicalRecordViewSet,
    NotificationViewSet,
    PatientViewSet,
    PaymentViewSet,
    PrescriptionViewSet,
    RegisterDoctorView,
    RegisterPatientView,
    ReportsOverviewView,
    TokenView,
)

router = DefaultRouter()
router.register("departments", DepartmentViewSet, basename="department")
router.register("doctors", DoctorViewSet, basename="doctor")
router.register("patients", PatientViewSet, basename="patient")
router.register("appointments", AppointmentViewSet, basename="appointment")
router.register("medical-records", MedicalRecordViewSet, basename="medicalrecord")
router.register("prescriptions", PrescriptionViewSet, basename="prescription")
router.register("invoices", InvoiceViewSet, basename="invoice")
router.register("payments", PaymentViewSet, basename="payment")
router.register("notifications", NotificationViewSet, basename="notification")
router.register("audit-logs", AuditLogViewSet, basename="auditlog")

urlpatterns = [
    path("auth/login/", TokenView.as_view(), name="auth-login"),
    path("auth/register/patient/", RegisterPatientView.as_view(), name="auth-register-patient"),
    path("auth/register/doctor/", RegisterDoctorView.as_view(), name="auth-register-doctor"),
    path("me/", MeView.as_view(), name="me"),
    path("ai/assistant/", AIAssistantView.as_view(), name="ai-assistant"),
    path("reports/overview/", ReportsOverviewView.as_view(), name="reports-overview"),
    *router.urls,
]
