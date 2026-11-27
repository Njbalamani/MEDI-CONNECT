from decimal import Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError
from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncMonth
from django.http import FileResponse, HttpResponse
from rest_framework import mixins, status, viewsets
from rest_framework.authtoken.models import Token
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import SAFE_METHODS, AllowAny, BasePermission, IsAuthenticated
from rest_framework.response import Response

from apps.ai.services import assistant_reply
from apps.appointments.models import Appointment
from apps.appointments.services import (
    appointment_ics,
    book_appointment,
    cancel_appointment,
    get_available_slots,
    reschedule_appointment,
)
from apps.audit.models import AuditLog
from apps.audit.services import log_action
from apps.billing.models import Invoice, Payment
from apps.billing.services import create_razorpay_order, verify_razorpay_payment
from apps.core.permissions import ADMIN, DOCTOR, PATIENT, RECEPTION, has_role
from apps.doctors.models import Department, DoctorProfile
from apps.notifications.models import Notification
from apps.patients.models import MedicalRecord, PatientProfile
from apps.prescriptions.models import Prescription
from apps.prescriptions.services import create_prescription, generate_prescription_pdf

from .serializers import (
    AISerializer,
    AppointmentCancelSerializer,
    AppointmentRescheduleSerializer,
    AppointmentSerializer,
    AppointmentSlotSerializer,
    AuditLogSerializer,
    DepartmentSerializer,
    DoctorProfileSerializer,
    DoctorScheduleSerializer,
    InvoiceSerializer,
    LoginSerializer,
    MedicalRecordSerializer,
    NotificationSerializer,
    PatientProfileSerializer,
    PaymentSerializer,
    PrescriptionSerializer,
    RegisterDoctorSerializer,
    RegisterPatientSerializer,
    ReportSerializer,
    UserSerializer,
)


def _is_admin(user):
    return has_role(user, ADMIN) or bool(getattr(user, "is_superuser", False))


def _patient_profile(user):
    profile = getattr(user, "patient_profile", None)
    if profile is not None:
        return profile
    return PatientProfile.objects.filter(user=user).first()


def _doctor_profile(user):
    profile = getattr(user, "doctor_profile", None)
    if profile is not None:
        return profile
    return DoctorProfile.objects.filter(user=user).first()


def _raise_service_error(error):
    messages = getattr(error, "messages", None)
    if messages:
        raise ValidationError({"detail": messages})
    raise ValidationError(str(error))


class IsAdminRole(BasePermission):
    def has_permission(self, request, view):
        return _is_admin(request.user)


class IsPatientRole(BasePermission):
    def has_permission(self, request, view):
        return has_role(request.user, PATIENT)


class IsDoctorRole(BasePermission):
    def has_permission(self, request, view):
        return has_role(request.user, DOCTOR)


class IsAdminOrReceptionRole(BasePermission):
    def has_permission(self, request, view):
        return _is_admin(request.user) or has_role(request.user, RECEPTION)


class IsAdminOrReadOnly(BasePermission):
    def has_permission(self, request, view):
        return request.method in SAFE_METHODS or _is_admin(request.user)


class IsAppointmentParticipant(BasePermission):
    def has_permission(self, request, view):
        return True

    def has_object_permission(self, request, view, obj):
        user = request.user
        if _is_admin(user):
            return True
        if has_role(user, PATIENT):
            return obj.patient.user_id == user.pk
        if has_role(user, DOCTOR):
            return obj.doctor.user_id == user.pk
        return False


class IsOwnProfileOrAdmin(BasePermission):
    def has_permission(self, request, view):
        return True

    def has_object_permission(self, request, view, obj):
        user = request.user
        if _is_admin(user) or has_role(user, RECEPTION):
            return True
        return has_role(user, PATIENT) and obj.user_id == user.pk


class IsOwnRecordOrAuthorizedDoctor(BasePermission):
    def has_permission(self, request, view):
        return True

    def has_object_permission(self, request, view, obj):
        user = request.user
        if _is_admin(user):
            return True
        if has_role(user, PATIENT):
            return obj.patient.user_id == user.pk
        if has_role(user, DOCTOR):
            doctor = _doctor_profile(user)
            if doctor is not None and obj.doctor_id == doctor.pk:
                return True
            return Appointment.objects.filter(patient=obj.patient, doctor__user=user).exists()
        return False


class IsInvoiceOwnerOrAdmin(BasePermission):
    def has_permission(self, request, view):
        return True

    def has_object_permission(self, request, view, obj):
        user = request.user
        if _is_admin(user):
            return True
        invoice = obj.invoice if isinstance(obj, Payment) else obj
        return has_role(user, PATIENT) and invoice.patient.user_id == user.pk


def _me_payload(user, request):
    context = {"request": request}
    payload = {"user": UserSerializer(user, context=context).data}
    patient = _patient_profile(user)
    if patient is not None:
        payload["patient_profile"] = PatientProfileSerializer(patient, context=context).data
    doctor = _doctor_profile(user)
    if doctor is not None:
        payload["doctor_profile"] = DoctorProfileSerializer(doctor, context=context).data
    return payload


class TokenView(GenericAPIView):
    serializer_class = LoginSerializer
    permission_classes = [AllowAny]
    throttle_scope = "auth"

    def post(self, request):
        serializer = LoginSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]
        token, _created = Token.objects.get_or_create(user=user)
        return Response(
            {
                "token": token.key,
                "user": UserSerializer(user, context={"request": request}).data,
            },
            status=status.HTTP_200_OK,
        )


class RegisterPatientView(GenericAPIView):
    serializer_class = RegisterPatientSerializer
    permission_classes = [AllowAny]
    throttle_scope = "auth"

    def post(self, request):
        serializer = RegisterPatientSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        try:
            user = serializer.save()
        except (ValueError, DjangoValidationError) as error:
            _raise_service_error(error)
        log_action(actor=user, action="patient.registered", metadata={"user_id": user.pk}, request=request)
        return Response(UserSerializer(user, context={"request": request}).data, status=status.HTTP_201_CREATED)


class RegisterDoctorView(GenericAPIView):
    serializer_class = RegisterDoctorSerializer
    permission_classes = [AllowAny]
    throttle_scope = "auth"

    def post(self, request):
        serializer = RegisterDoctorSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        try:
            user = serializer.save()
        except (ValueError, DjangoValidationError) as error:
            _raise_service_error(error)
        log_action(actor=user, action="doctor.registered", metadata={"user_id": user.pk}, request=request)
        return Response(UserSerializer(user, context={"request": request}).data, status=status.HTTP_201_CREATED)


class MeView(GenericAPIView):
    serializer_class = UserSerializer
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(_me_payload(request.user, request))

    def patch(self, request):
        serializer = UserSerializer(
            request.user,
            data=request.data,
            partial=True,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        log_action(
            actor=request.user,
            action="user.updated",
            metadata={"fields": sorted(request.data.keys())},
            request=request,
        )
        return Response(_me_payload(request.user, request))


class DepartmentViewSet(viewsets.ModelViewSet):
    queryset = Department.objects.all().order_by("name")
    serializer_class = DepartmentSerializer
    permission_classes = [IsAuthenticated, IsAdminOrReadOnly]
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ("name", "code", "description")
    ordering_fields = ("name", "code", "created_at")


class DoctorViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = DoctorProfile.objects.select_related("user", "department").all()
    serializer_class = DoctorProfileSerializer
    permission_classes = [IsAuthenticated]
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ("doctor_id", "specialization", "user__email", "department__name")
    ordering_fields = ("doctor_id", "years_experience", "consultation_fee")

    @action(detail=True, methods=["get"], url_path="available-slots")
    def available_slots(self, request, pk=None):
        doctor = self.get_object()
        slots = get_available_slots(
            doctor=doctor,
            date_from=request.query_params.get("date_from"),
            date_to=request.query_params.get("date_to"),
        )
        page = self.paginate_queryset(slots)
        if page is not None:
            serializer = AppointmentSlotSerializer(page, many=True, context={"request": request})
            return self.get_paginated_response(serializer.data)
        serializer = AppointmentSlotSerializer(slots, many=True, context={"request": request})
        return Response(serializer.data)

    @action(detail=True, methods=["get", "post"], url_path="schedule")
    def schedule(self, request, pk=None):
        doctor = self.get_object()
        if request.method == "GET":
            schedules = doctor.schedules.all().order_by("weekday", "start_time")
            page = self.paginate_queryset(schedules)
            if page is not None:
                serializer = DoctorScheduleSerializer(page, many=True, context={"request": request})
                return self.get_paginated_response(serializer.data)
            serializer = DoctorScheduleSerializer(schedules, many=True, context={"request": request})
            return Response(serializer.data)

        own_profile = _doctor_profile(request.user)
        if not _is_admin(request.user) and (own_profile is None or own_profile.pk != doctor.pk):
            raise PermissionDenied("You can only manage your own schedule.")

        serializer = DoctorScheduleSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        try:
            schedule = serializer.save(doctor=doctor)
        except IntegrityError as error:
            raise ValidationError({"detail": "A schedule with this weekday and start time already exists."}) from error
        log_action(
            actor=request.user,
            action="doctor_schedule.created",
            target=schedule,
            request=request,
            metadata={"doctor_id": doctor.pk},
        )
        return Response(
            DoctorScheduleSerializer(schedule, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


class PatientViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = PatientProfile.objects.select_related("user").all()
    serializer_class = PatientProfileSerializer
    permission_classes = [IsAuthenticated, IsAdminOrReceptionRole]
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ("patient_id", "user__email", "user__first_name", "user__last_name")
    ordering_fields = ("patient_id", "created_at")

    def get_queryset(self):
        queryset = super().get_queryset()
        user = self.request.user
        if _is_admin(user) or has_role(user, RECEPTION):
            return queryset
        if has_role(user, PATIENT):
            return queryset.filter(user=user)
        return queryset.none()

    @action(detail=False, methods=["get"], permission_classes=[IsAuthenticated, IsPatientRole], url_path="me")
    def me(self, request):
        patient = _patient_profile(request.user)
        if patient is None:
            raise PermissionDenied("Patient profile not found.")
        serializer = PatientProfileSerializer(patient, context={"request": request})
        return Response(serializer.data)


class AppointmentViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = AppointmentSerializer
    permission_classes = [IsAuthenticated, IsAppointmentParticipant]
    filter_backends = [OrderingFilter]
    ordering_fields = ("created_at", "status", "slot__date")

    def get_queryset(self):
        queryset = Appointment.objects.select_related(
            "patient__user",
            "doctor__user",
            "doctor__department",
            "slot",
        )
        user = self.request.user
        if _is_admin(user):
            return queryset
        if has_role(user, PATIENT):
            return queryset.filter(patient__user=user)
        if has_role(user, DOCTOR):
            return queryset.filter(doctor__user=user)
        return queryset.none()

    def create(self, request, *args, **kwargs):
        if not has_role(request.user, PATIENT):
            raise PermissionDenied("Only patients can book appointments.")
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated_data = serializer.validated_data
        try:
            appointment = book_appointment(
                request.user,
                doctor_id=validated_data["doctor"],
                slot_id=validated_data["slot"],
                reason=validated_data.get("reason", ""),
            )
        except (ValueError, DjangoValidationError) as error:
            _raise_service_error(error)
        return Response(self.get_serializer(appointment).data, status=status.HTTP_201_CREATED)

    def _check_actor(self, appointment, user):
        if _is_admin(user):
            return
        if has_role(user, PATIENT) and appointment.patient.user_id != user.pk:
            raise PermissionDenied("You can only manage your own appointments.")
        if has_role(user, DOCTOR) and appointment.doctor.user_id != user.pk:
            raise PermissionDenied("You can only manage your own appointments.")

    @action(detail=True, methods=["post"], url_path="reschedule")
    def reschedule(self, request, pk=None):
        appointment = self.get_object()
        self._check_actor(appointment, request.user)
        serializer = AppointmentRescheduleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            updated = reschedule_appointment(
                appointment,
                new_slot_id=serializer.validated_data["slot_id"],
                actor=request.user,
            )
        except (ValueError, DjangoValidationError) as error:
            _raise_service_error(error)
        return Response(self.get_serializer(updated).data)

    @action(detail=True, methods=["post"], url_path="cancel")
    def cancel(self, request, pk=None):
        appointment = self.get_object()
        self._check_actor(appointment, request.user)
        serializer = AppointmentCancelSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            updated = cancel_appointment(
                appointment,
                actor=request.user,
                reason=serializer.validated_data.get("reason", ""),
            )
        except (ValueError, DjangoValidationError) as error:
            _raise_service_error(error)
        return Response(self.get_serializer(updated).data)

    @action(detail=True, methods=["get"], url_path="calendar")
    def calendar(self, request, pk=None):
        appointment = self.get_object()
        self._check_actor(appointment, request.user)
        response = HttpResponse(appointment_ics(appointment), content_type="text/calendar; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="appointment-{appointment.pk}.ics"'
        return response


class MedicalRecordViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = MedicalRecordSerializer
    permission_classes = [IsAuthenticated, IsOwnRecordOrAuthorizedDoctor]
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ("title", "record_type", "description")
    ordering_fields = ("record_date", "created_at")

    def get_queryset(self):
        queryset = MedicalRecord.objects.select_related("patient__user", "doctor__user", "created_by")
        user = self.request.user
        if _is_admin(user):
            return queryset
        if has_role(user, PATIENT):
            return queryset.filter(patient__user=user)
        if has_role(user, DOCTOR):
            return queryset.filter(Q(doctor__user=user) | Q(patient__appointments__doctor__user=user)).distinct()
        return queryset.none()

    def create(self, request, *args, **kwargs):
        user = request.user
        if not (has_role(user, PATIENT) or has_role(user, DOCTOR) or _is_admin(user)):
            raise PermissionDenied("You cannot create medical records.")
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        patient = serializer.validated_data["patient"]

        if has_role(user, PATIENT) and patient.user_id != user.pk:
            raise PermissionDenied("You can only create records for yourself.")
        if has_role(user, DOCTOR):
            doctor = _doctor_profile(user)
            if doctor is None or not Appointment.objects.filter(patient=patient, doctor=doctor).exists():
                raise PermissionDenied("You are not assigned to this patient.")

        record = serializer.save(created_by=user)
        log_action(
            actor=user,
            action="medical_record.created",
            target=record,
            patient=patient,
            request=request,
            metadata={"record_type": record.record_type},
        )
        return Response(self.get_serializer(record).data, status=status.HTTP_201_CREATED)


class PrescriptionViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = PrescriptionSerializer
    permission_classes = [IsAuthenticated]
    filter_backends = [OrderingFilter]
    ordering_fields = ("issued_at",)

    def get_queryset(self):
        queryset = Prescription.objects.select_related(
            "patient__user",
            "doctor__user",
            "doctor__department",
            "appointment",
        ).prefetch_related("items")
        user = self.request.user
        if _is_admin(user):
            return queryset
        if has_role(user, PATIENT):
            return queryset.filter(patient__user=user)
        if has_role(user, DOCTOR):
            return queryset.filter(doctor__user=user)
        return queryset.none()

    def create(self, request, *args, **kwargs):
        if not has_role(request.user, DOCTOR):
            raise PermissionDenied("Only doctors can create prescriptions.")
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        validated_data = serializer.validated_data
        patient = validated_data["patient"]
        appointment = validated_data.get("appointment")
        try:
            prescription = create_prescription(
                request.user,
                patient_id=patient.pk,
                items=validated_data["items"],
                clinical_summary=validated_data.get("clinical_summary", ""),
                appointment_id=appointment.pk if appointment is not None else None,
                follow_up_date=validated_data.get("follow_up_date"),
            )
        except (ValueError, DjangoValidationError) as error:
            _raise_service_error(error)
        return Response(self.get_serializer(prescription).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["get"], url_path="pdf")
    def pdf(self, request, pk=None):
        prescription = self.get_object()
        try:
            generate_prescription_pdf(prescription)
        except (ValueError, OSError) as error:
            _raise_service_error(error)
        if prescription.pdf_file:
            return FileResponse(
                prescription.pdf_file.open("rb"),
                content_type="application/pdf",
                as_attachment=True,
                filename=f"prescription-{prescription.pk}.pdf",
            )
        return HttpResponse(status=status.HTTP_404_NOT_FOUND)


class InvoiceViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = InvoiceSerializer
    permission_classes = [IsAuthenticated, IsInvoiceOwnerOrAdmin]
    filter_backends = [OrderingFilter]
    ordering_fields = ("issue_date", "due_date", "total_amount")

    def get_queryset(self):
        queryset = Invoice.objects.select_related(
            "patient__user",
            "appointment__doctor__user",
            "appointment__slot",
        )
        user = self.request.user
        if _is_admin(user):
            return queryset
        if has_role(user, PATIENT):
            return queryset.filter(patient__user=user)
        return queryset.none()

    @action(detail=True, methods=["post"], url_path="pay")
    def pay(self, request, pk=None):
        invoice = self.get_object()
        if invoice.status == Invoice.Status.PAID:
            raise ValidationError({"detail": "Invoice is already paid."})
        try:
            order = create_razorpay_order(invoice)
        except (ValueError, ImportError) as error:
            _raise_service_error(error)
        log_action(
            actor=request.user,
            action="invoice.payment_started",
            target=invoice,
            patient=invoice.patient,
            request=request,
            metadata={"invoice_id": invoice.pk},
        )
        return Response(order)

    @action(detail=True, methods=["post"], url_path="verify")
    def verify(self, request, pk=None):
        invoice = self.get_object()
        try:
            payment = verify_razorpay_payment(request.data, invoice, user=request.user)
        except (ValueError, ImportError) as error:
            _raise_service_error(error)
        return Response(PaymentSerializer(payment, context={"request": request}).data)


class PaymentViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = PaymentSerializer
    permission_classes = [IsAuthenticated, IsInvoiceOwnerOrAdmin]
    filter_backends = [OrderingFilter]
    ordering_fields = ("created_at", "paid_at", "amount")

    def get_queryset(self):
        queryset = Payment.objects.select_related("invoice__patient__user")
        user = self.request.user
        if _is_admin(user):
            return queryset
        if has_role(user, PATIENT):
            return queryset.filter(invoice__patient__user=user)
        return queryset.none()


class NotificationViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    queryset = Notification.objects.all()
    serializer_class = NotificationSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Notification.objects.filter(recipient=self.request.user)

    @action(detail=True, methods=["post"], url_path="mark-read")
    def mark_read(self, request, pk=None):
        notification = self.get_object()
        notification.mark_read()
        return Response(NotificationSerializer(notification, context={"request": request}).data)

    @action(detail=False, methods=["post"], url_path="mark-all-read")
    def mark_all_read(self, request):
        updated = self.get_queryset().filter(is_read=False).update(is_read=True)
        return Response({"updated": updated})


class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = AuditLog.objects.select_related("actor", "patient__user").all()
    serializer_class = AuditLogSerializer
    permission_classes = [IsAuthenticated, IsAdminRole]
    filter_backends = [OrderingFilter, SearchFilter]
    search_fields = ("action", "actor__email", "target_model", "patient__user__email")
    ordering_fields = ("created_at", "action")


class AIAssistantView(GenericAPIView):
    serializer_class = AISerializer
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = AISerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reply = assistant_reply(serializer.validated_data["message"], user=request.user)
        return Response({"response": reply})


class ReportsOverviewView(GenericAPIView):
    serializer_class = ReportSerializer
    permission_classes = [IsAuthenticated, IsAdminRole]

    def get(self, request):
        monthly_rows = (
            Appointment.objects.annotate(month=TruncMonth("slot__date"))
            .values("month")
            .annotate(count=Count("id"))
            .order_by("month")
        )
        monthly_appointments = [
            {
                "month": row["month"].strftime("%Y-%m") if row["month"] else None,
                "appointments": row["count"],
            }
            for row in monthly_rows
        ]
        revenue = Payment.objects.filter(status=Payment.Status.CAPTURED).aggregate(total=Sum("amount"))["total"]
        payload = {
            "patients": PatientProfile.objects.count(),
            "doctors": DoctorProfile.objects.count(),
            "appointments": Appointment.objects.count(),
            "revenue": revenue or Decimal("0.00"),
            "monthly_appointments": monthly_appointments,
        }
        return Response(ReportSerializer(payload).data)
