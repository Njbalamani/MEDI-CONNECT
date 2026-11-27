from datetime import timedelta
from io import BytesIO

from django import forms
from django.apps import apps as django_apps
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import FieldError, ValidationError
from django.db import DatabaseError, connection
from django.db.models import Q, Sum
from django.http import FileResponse, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from apps.accounts.forms import LoginForm
from apps.appointments.models import Appointment
from apps.appointments.services import (
    appointment_ics as build_appointment_ics,
    book_appointment as book_appointment_service,
    cancel_appointment as cancel_appointment_service,
    generate_slots,
    get_available_slots,
    reschedule_appointment as reschedule_appointment_service,
)
from apps.billing.models import Invoice
from apps.billing.services import (
    create_invoice_for_appointment,
    create_razorpay_order,
    generate_receipt_pdf,
)
from apps.core.decorators import admin_only, doctor_only, patient_only, role_required
from apps.core.permissions import DOCTOR, PATIENT, STAFF_ROLES
from apps.doctors.models import Department, DoctorProfile, DoctorSchedule
from apps.doctors.services import register_doctor as register_doctor_service
from apps.notifications.services import create_notification
from apps.patients.models import MedicalRecord, PatientProfile
from apps.patients.services import register_patient as register_patient_service
from apps.prescriptions.models import Prescription
from apps.prescriptions.services import generate_prescription_pdf

NOTIFICATION_MODEL_NAMES = ("Notification", "NotificationRecord", "UserNotification")


def _style_form(form):
    for field in form.fields.values():
        field.widget.attrs.setdefault("class", "form-control")
    return form


class RegistrationBaseForm(forms.Form):
    email = forms.EmailField(widget=forms.EmailInput(attrs={"autocomplete": "email"}))
    first_name = forms.CharField(max_length=150, widget=forms.TextInput(attrs={"autocomplete": "given-name"}))
    last_name = forms.CharField(max_length=150, widget=forms.TextInput(attrs={"autocomplete": "family-name"}))
    phone = forms.CharField(max_length=30, required=False, widget=forms.TextInput(attrs={"autocomplete": "tel"}))
    date_of_birth = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))
    address = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 3}))
    password1 = forms.CharField(widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    password2 = forms.CharField(widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_form(self)

    def clean_password2(self):
        password1 = self.cleaned_data.get("password1")
        password2 = self.cleaned_data.get("password2")
        if password1 and password2 and password1 != password2:
            raise forms.ValidationError("Passwords do not match.")
        if password2:
            validate_password(password2)
        return password2

    def user_kwargs(self):
        data = self.cleaned_data
        return {
            "email": data.get("email"),
            "password": data.get("password1"),
            "full_name": f"{data.get('first_name', '')} {data.get('last_name', '')}".strip(),
            "phone": data.get("phone", ""),
            "date_of_birth": data.get("date_of_birth"),
            "address": data.get("address", ""),
        }


class PatientRegistrationForm(RegistrationBaseForm):
    pass


class DoctorRegistrationForm(RegistrationBaseForm):
    department = forms.ModelChoiceField(queryset=Department.objects.all())
    specialization = forms.CharField(max_length=150)
    consultation_fee = forms.DecimalField(max_digits=10, decimal_places=2, min_value=0)
    license_number = forms.CharField(max_length=100)
    years_experience = forms.IntegerField(min_value=0, initial=0)
    bio = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 4}))
    is_accepting_patients = forms.BooleanField(required=False, initial=True)


class DepartmentForm(forms.ModelForm):
    class Meta:
        model = Department
        fields = ("name", "code", "description")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_form(self)


class DoctorScheduleForm(forms.ModelForm):
    class Meta:
        model = DoctorSchedule
        fields = ("doctor", "weekday", "start_time", "end_time", "slot_duration_minutes", "is_active")
        widgets = {
            "start_time": forms.TimeInput(attrs={"type": "time"}),
            "end_time": forms.TimeInput(attrs={"type": "time"}),
        }

    def __init__(self, *args, doctor=None, **kwargs):
        super().__init__(*args, **kwargs)
        _style_form(self)
        if doctor is not None:
            self.fields["doctor"].queryset = DoctorProfile.objects.filter(pk=doctor.pk)
            self.fields["doctor"].initial = doctor.pk
            self.fields["doctor"].widget = forms.HiddenInput()


class MedicalRecordForm(forms.ModelForm):
    class Meta:
        model = MedicalRecord
        fields = ("patient", "doctor", "title", "record_type", "description", "record_date", "document")
        widgets = {
            "record_date": forms.DateInput(attrs={"type": "date"}),
            "description": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _style_form(self)


def _role_redirect(user):
    role = getattr(user, "role", None)
    if role == PATIENT:
        return redirect("patient_dashboard")
    if role == DOCTOR:
        return redirect("doctor_dashboard")
    if role == "admin":
        return redirect("admin_dashboard")
    if role in STAFF_ROLES or getattr(user, "is_staff", False):
        return redirect("doctor_list")
    return redirect("landing")


def _display_name(user):
    full_name = str(user.get_full_name() or "").strip()
    return full_name or getattr(user, "email", str(user))


def _add_service_errors(form, error):
    if isinstance(error, ValidationError) and hasattr(error, "error_dict"):
        for field, messages_for_field in error.message_dict.items():
            target = field if field in form.fields else None
            for message in messages_for_field:
                form.add_error(target, message)
        return
    form.add_error(None, str(error))


def _safe_next(request):
    candidate = request.POST.get("next") or request.GET.get("next") or ""
    if candidate and url_has_allowed_host_and_scheme(
        candidate,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return candidate
    return ""


def _patient_profile(user):
    if getattr(user, "role", None) != PATIENT:
        return None
    return PatientProfile.objects.select_related("user").filter(user=user).first()


def _doctor_profile(user):
    if getattr(user, "role", None) != DOCTOR:
        return None
    return DoctorProfile.objects.select_related("user", "department").filter(user=user).first()


def _appointment_queryset():
    return Appointment.objects.select_related(
        "patient__user",
        "doctor__user",
        "doctor__department",
        "slot",
    )


def _visible_appointments(user):
    queryset = _appointment_queryset()
    role = getattr(user, "role", None)
    if role == PATIENT:
        return queryset.filter(patient__user=user)
    if role == DOCTOR:
        return queryset.filter(doctor__user=user)
    if role in STAFF_ROLES or getattr(user, "is_staff", False):
        return queryset
    return queryset.none()


def _can_manage_appointment(user, appointment):
    role = getattr(user, "role", None)
    if role in STAFF_ROLES or getattr(user, "is_staff", False):
        return True
    if role == PATIENT:
        return appointment.patient.user_id == user.pk
    if role == DOCTOR:
        return appointment.doctor.user_id == user.pk
    return False


def _visible_prescriptions(user):
    queryset = Prescription.objects.select_related(
        "patient__user",
        "doctor__user",
        "appointment__slot",
    ).all()
    role = getattr(user, "role", None)
    if role == PATIENT:
        return queryset.filter(patient__user=user)
    if role == DOCTOR:
        return queryset.filter(doctor__user=user)
    if role in STAFF_ROLES or getattr(user, "is_staff", False):
        return queryset
    return queryset.none()


def _visible_invoices(user):
    queryset = Invoice.objects.select_related(
        "patient__user",
        "appointment__doctor__user",
        "appointment__slot",
    ).all()
    role = getattr(user, "role", None)
    if role == PATIENT:
        return queryset.filter(patient__user=user)
    if role == DOCTOR:
        return queryset.filter(appointment__doctor__user=user)
    if role in STAFF_ROLES or getattr(user, "is_staff", False):
        return queryset
    return queryset.none()


def _notification_model():
    for model_name in NOTIFICATION_MODEL_NAMES:
        try:
            return django_apps.get_model("notifications", model_name)
        except LookupError:
            continue
    return None


def _model_field_names(model):
    return {field.name for field in model._meta.get_fields()}


def _notifications_for(user):
    model = _notification_model()
    if model is None:
        return []
    fields = _model_field_names(model)
    queryset = model.objects.all()
    if "user" in fields:
        queryset = queryset.filter(user=user)
    elif "recipient" in fields:
        queryset = queryset.filter(recipient=user)
    elif "owner" in fields:
        queryset = queryset.filter(owner=user)
    else:
        return model.objects.none()
    ordering = "-created_at" if "created_at" in fields else "-pk"
    try:
        return queryset.order_by(ordering)
    except (FieldError, ValueError):
        return queryset


def _unread_notification_count(user):
    notifications = _notifications_for(user)
    if isinstance(notifications, list):
        return sum(1 for item in notifications if not getattr(item, "is_read", True))
    fields = _model_field_names(notifications.model)
    if "is_read" in fields:
        return notifications.filter(is_read=False).count()
    if "read" in fields:
        return notifications.filter(read=False).count()
    if "unread" in fields:
        return notifications.filter(unread=True).count()
    return 0


def _mark_notifications_read(user, notification_ids=None):
    model = _notification_model()
    if model is None:
        return 0
    fields = _model_field_names(model)
    queryset = model.objects.all()
    if "user" in fields:
        queryset = queryset.filter(user=user)
    elif "recipient" in fields:
        queryset = queryset.filter(recipient=user)
    elif "owner" in fields:
        queryset = queryset.filter(owner=user)
    else:
        return 0
    if notification_ids is not None:
        queryset = queryset.filter(pk__in=notification_ids)
    updates = {}
    if "is_read" in fields:
        updates["is_read"] = True
    elif "read" in fields:
        updates["read"] = True
    elif "unread" in fields:
        updates["unread"] = False
    if "read_at" in fields:
        updates["read_at"] = timezone.now()
    if not updates:
        return 0
    try:
        return queryset.update(**updates)
    except (FieldError, ValueError):
        return 0


def _invoice_context(invoice, payment_order=None):
    return {
        "invoice": invoice,
        "payments": invoice.payments.all(),
        "payment_order": payment_order,
    }


def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        return JsonResponse(
            {"status": "error", "database": "error", "service": "MediConnect"},
            status=503,
        )
    return JsonResponse({"status": "ok", "database": "ok", "service": "MediConnect"})


def landing(request):
    context = {
        "doctor_count": DoctorProfile.objects.count(),
        "department_count": Department.objects.count(),
        "patient_count": PatientProfile.objects.count(),
        "appointment_count": Appointment.objects.count(),
    }
    return render(request, "landing.html", context)


def login_view(request):
    if request.user.is_authenticated:
        return _role_redirect(request.user)
    next_url = _safe_next(request)
    if request.method == "POST":
        form = LoginForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            login(request, user)
            return redirect(next_url) if next_url else _role_redirect(user)
    else:
        form = LoginForm(request)
    return render(request, "accounts/login.html", {"form": _style_form(form), "next_url": next_url})


def register_patient(request):
    if request.user.is_authenticated:
        return _role_redirect(request.user)
    if request.method == "POST":
        form = PatientRegistrationForm(request.POST)
        if form.is_valid():
            try:
                user = register_patient_service(**form.user_kwargs())
            except (ValidationError, ValueError, TypeError) as error:
                _add_service_errors(form, error)
            else:
                login(request, user)
                messages.success(request, "Your patient account is ready.")
                return _role_redirect(user)
    else:
        form = PatientRegistrationForm()
    return render(request, "accounts/register_patient.html", {"form": form})


def register_doctor(request):
    if request.user.is_authenticated:
        return _role_redirect(request.user)
    if request.method == "POST":
        form = DoctorRegistrationForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            kwargs = form.user_kwargs()
            kwargs.update(
                {
                    "department": data["department"],
                    "specialization": data["specialization"],
                    "consultation_fee": data["consultation_fee"],
                    "license_number": data["license_number"],
                    "years_experience": data["years_experience"],
                    "bio": data.get("bio", ""),
                    "is_accepting_patients": data.get("is_accepting_patients", False),
                }
            )
            try:
                user = register_doctor_service(**kwargs)
            except (ValidationError, ValueError, TypeError) as error:
                _add_service_errors(form, error)
            else:
                login(request, user)
                messages.success(request, "Your doctor account is ready.")
                return _role_redirect(user)
    else:
        form = DoctorRegistrationForm()
    return render(request, "accounts/register_doctor.html", {"form": form})


@role_required()
def dashboard(request):
    return _role_redirect(request.user)


@role_required()
def logout_view(request):
    logout(request)
    messages.info(request, "You have been signed out.")
    return redirect("landing")


@patient_only
def patient_dashboard(request):
    profile = _patient_profile(request.user)
    appointments = _appointment_queryset().filter(patient=profile) if profile else Appointment.objects.none()
    today = timezone.localdate()
    upcoming = (
        appointments.filter(slot__date__gte=today)
        .exclude(status__in=(Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW))
        .order_by("slot__date", "slot__start_time")[:5]
    )
    notifications = _notifications_for(request.user)
    return render(
        request,
        "patients/dashboard.html",
        {
            "profile": profile,
            "appointment_count": appointments.count(),
            "upcoming_appointments": upcoming,
            "notifications": notifications[:5] if not isinstance(notifications, list) else notifications[:5],
            "unread_count": _unread_notification_count(request.user),
        },
    )


@doctor_only
def doctor_dashboard(request):
    profile = _doctor_profile(request.user)
    today = timezone.localdate()
    today_appointments = (
        _appointment_queryset().filter(doctor=profile, slot__date=today).order_by("slot__start_time")
        if profile
        else Appointment.objects.none()
    )
    schedules = (
        DoctorSchedule.objects.filter(doctor=profile, is_active=True).order_by("weekday", "start_time")[:7]
        if profile
        else []
    )
    completeness_values = []
    if profile:
        completeness_values = [
            request.user.first_name,
            request.user.last_name,
            request.user.phone,
            profile.specialization,
            profile.license_number,
            profile.bio,
            profile.consultation_fee,
        ]
    completeness = (
        round(sum(1 for value in completeness_values if value and str(value).strip()) / len(completeness_values) * 100)
        if completeness_values
        else 0
    )
    return render(
        request,
        "doctors/dashboard.html",
        {
            "profile": profile,
            "today_appointments": today_appointments,
            "schedules": schedules,
            "completeness": completeness,
            "upcoming_count": _appointment_queryset()
            .filter(doctor=profile, slot__date__gte=today)
            .exclude(status__in=(Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW))
            .count()
            if profile
            else 0,
        },
    )


@admin_only
def admin_dashboard(request):
    if request.method == "POST":
        form_type = request.POST.get("form_type")
        if form_type == "department":
            form = DepartmentForm(request.POST)
            if form.is_valid():
                form.save()
                messages.success(request, "Department created.")
            else:
                messages.error(request, "Please correct the department details.")
        elif form_type == "schedule":
            form = DoctorScheduleForm(request.POST)
            if form.is_valid():
                form.save()
                messages.success(request, "Doctor schedule created.")
            else:
                messages.error(request, "Please correct the schedule details.")
        return redirect("admin_dashboard")

    revenue = Invoice.objects.aggregate(total=Sum("total_amount"))["total"] or 0
    paid_revenue = (
        Invoice.objects.filter(status=Invoice.Status.PAID).aggregate(total=Sum("total_amount"))["total"] or 0
    )
    context = {
        "department_count": Department.objects.count(),
        "doctor_count": DoctorProfile.objects.count(),
        "patient_count": PatientProfile.objects.count(),
        "appointment_count": Appointment.objects.count(),
        "revenue": revenue,
        "paid_revenue": paid_revenue,
        "departments": Department.objects.all()[:8],
        "recent_appointments": _appointment_queryset()[:6],
        "department_form": DepartmentForm(),
        "schedule_form": DoctorScheduleForm(),
    }
    return render(request, "web/admin.html", context)


@role_required()
def doctor_list(request):
    query = request.GET.get("q", "").strip()
    specialization = request.GET.get("specialization", "").strip()
    queryset = DoctorProfile.objects.select_related("user", "department").all()
    if query:
        queryset = queryset.filter(
            Q(user__first_name__icontains=query)
            | Q(user__last_name__icontains=query)
            | Q(user__email__icontains=query)
            | Q(specialization__icontains=query)
            | Q(department__name__icontains=query)
        )
    if specialization:
        queryset = queryset.filter(specialization__iexact=specialization)
    specializations = (
        DoctorProfile.objects.values_list("specialization", flat=True).distinct().order_by("specialization")
    )
    return render(
        request,
        "doctors/list.html",
        {
            "doctors": queryset,
            "query": query,
            "specialization": specialization,
            "specializations": specializations,
        },
    )


@role_required()
def doctor_detail(request, doctor_id):
    doctor = get_object_or_404(DoctorProfile.objects.select_related("user", "department"), pk=doctor_id)
    slots = get_available_slots(doctor=doctor)[:6]
    return render(request, "doctors/detail.html", {"doctor": doctor, "slots": slots})


@doctor_only
def doctor_schedule(request, doctor_id=None):
    doctor = _doctor_profile(request.user)
    if doctor is None:
        messages.error(request, "Complete your doctor profile to manage a schedule.")
        return redirect("dashboard")
    if doctor_id is not None and doctor_id != doctor.pk:
        return redirect("doctor_schedule")
    if request.method == "POST":
        form = DoctorScheduleForm(request.POST, doctor=doctor)
        if form.is_valid():
            form.save()
            try:
                generate_slots(doctor, timezone.localdate(), timezone.localdate() + timedelta(days=30))
            except ValueError as error:
                messages.error(request, str(error))
            messages.success(request, "Schedule saved.")
            return redirect("doctor_schedule")
    else:
        form = DoctorScheduleForm(doctor=doctor)
    schedules = DoctorSchedule.objects.filter(doctor=doctor).order_by("weekday", "start_time")
    return render(request, "doctors/schedule.html", {"doctor": doctor, "form": form, "schedules": schedules})


@patient_only
def appointment_book(request, doctor_id=None):
    selected_id = doctor_id or request.GET.get("doctor")
    doctors = DoctorProfile.objects.select_related("user", "department").filter(is_accepting_patients=True)
    doctor = None
    if selected_id:
        doctor = get_object_or_404(DoctorProfile.objects.select_related("user", "department"), pk=selected_id)
    return render(
        request,
        "appointments/book.html",
        {
            "doctor": doctor,
            "doctor_id": doctor.pk if doctor else 0,
            "doctors": doctors,
            "horizon_days": getattr(settings, "MEDICONNECT", {}).get("APPOINTMENT_HORIZON_DAYS", 30),
        },
    )


@role_required()
def appointment_list(request):
    status = request.GET.get("status", "").strip()
    appointments = _visible_appointments(request.user)
    if status:
        appointments = appointments.filter(status=status)
    return render(request, "appointments/list.html", {"appointments": appointments, "status": status})


@role_required()
def appointment_detail(request, appointment_id):
    appointment = get_object_or_404(_visible_appointments(request.user), pk=appointment_id)
    if request.method == "POST":
        action = request.POST.get("action")
        if not _can_manage_appointment(request.user, appointment):
            messages.error(request, "You cannot change this appointment.")
        elif action == "cancel":
            try:
                cancel_appointment_service(
                    appointment,
                    actor=request.user,
                    reason=request.POST.get("reason", ""),
                )
                messages.success(request, "Appointment cancelled.")
            except ValueError as error:
                messages.error(request, str(error))
        elif action == "reschedule":
            try:
                reschedule_appointment_service(appointment, request.POST.get("slot_id"), actor=request.user)
                messages.success(request, "Appointment rescheduled.")
            except ValueError as error:
                messages.error(request, str(error))
        elif action == "invoice" and getattr(request.user, "role", None) in STAFF_ROLES:
            try:
                invoice = create_invoice_for_appointment(appointment)
                messages.success(request, f"Invoice {invoice.invoice_number} created.")
                return redirect("invoice_detail", invoice_id=invoice.pk)
            except ValueError as error:
                messages.error(request, str(error))
        return redirect("appointment_detail", appointment_id=appointment.pk)
    slots = get_available_slots(doctor=appointment.doctor)[:12]
    return render(
        request,
        "appointments/detail.html",
        {
            "appointment": appointment,
            "can_manage": _can_manage_appointment(request.user, appointment),
            "slots": slots,
        },
    )


@role_required()
def appointment_ics(request, appointment_id):
    appointment = get_object_or_404(_visible_appointments(request.user), pk=appointment_id)
    response = HttpResponse(build_appointment_ics(appointment), content_type="text/calendar; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="mediconnect-appointment-{appointment.pk}.ics"'
    return response


@role_required()
def prescription_list(request):
    return render(request, "prescriptions/list.html", {"prescriptions": _visible_prescriptions(request.user)})


@role_required()
def prescription_detail(request, prescription_id):
    prescription = get_object_or_404(_visible_prescriptions(request.user), pk=prescription_id)
    return render(request, "prescriptions/detail.html", {"prescription": prescription})


@role_required()
def prescription_pdf(request, prescription_id):
    prescription = get_object_or_404(_visible_prescriptions(request.user), pk=prescription_id)
    content = generate_prescription_pdf(prescription)
    return FileResponse(
        BytesIO(content),
        as_attachment=True,
        filename=f"prescription-{prescription.pk}.pdf",
        content_type="application/pdf",
    )


@role_required()
def invoice_list(request):
    return render(request, "billing/invoices.html", {"invoices": _visible_invoices(request.user)})


@role_required()
def invoice_detail(request, invoice_id):
    invoice = get_object_or_404(_visible_invoices(request.user), pk=invoice_id)
    return render(request, "billing/invoice.html", _invoice_context(invoice))


@role_required()
def invoice_pay(request, invoice_id):
    invoice = get_object_or_404(_visible_invoices(request.user), pk=invoice_id)
    payment_order = None
    if request.method == "POST":
        try:
            payment_order = create_razorpay_order(invoice)
            messages.success(request, "Payment order created. Complete the payment to update this invoice.")
        except ValueError as error:
            messages.error(request, str(error))
    return render(request, "billing/invoice.html", _invoice_context(invoice, payment_order))


@role_required()
def invoice_receipt(request, invoice_id):
    invoice = get_object_or_404(_visible_invoices(request.user), pk=invoice_id)
    content = generate_receipt_pdf(invoice)
    return FileResponse(
        BytesIO(content),
        as_attachment=True,
        filename=f"receipt-{invoice.invoice_number}.pdf",
        content_type="application/pdf",
    )


@role_required()
def medical_records(request):
    user = request.user
    role = getattr(user, "role", None)
    records = MedicalRecord.objects.select_related(
        "patient__user",
        "doctor__user",
        "created_by",
    ).all()
    patient_profile = _patient_profile(user)
    doctor_profile = _doctor_profile(user)

    if role == PATIENT:
        if patient_profile is None:
            messages.error(request, "Complete your patient profile before uploading records.")
            return redirect("dashboard")
        records = records.filter(patient=patient_profile)
    elif role == DOCTOR:
        if doctor_profile is None:
            messages.error(request, "Complete your doctor profile before uploading records.")
            return redirect("dashboard")
        records = records.filter(
            Q(doctor=doctor_profile) | Q(patient__appointments__doctor=doctor_profile)
        ).distinct()
    elif role not in STAFF_ROLES and not getattr(user, "is_staff", False):
        records = records.none()

    form = MedicalRecordForm(request.POST or None, request.FILES or None)
    if role == PATIENT:
        form.fields["patient"].queryset = PatientProfile.objects.filter(pk=patient_profile.pk)
        form.fields["doctor"].queryset = DoctorProfile.objects.filter(
            appointments__patient=patient_profile,
            is_accepting_patients=True,
        ).distinct()
    elif role == DOCTOR:
        form.fields["patient"].queryset = (
            PatientProfile.objects.filter(appointments__doctor=doctor_profile).distinct()
        )
        form.fields["doctor"].queryset = DoctorProfile.objects.filter(pk=doctor_profile.pk)
        form.fields["doctor"].initial = doctor_profile.pk

    if request.method == "POST" and form.is_valid():
        record = form.save(commit=False)
        if role == PATIENT:
            record.patient = patient_profile
        elif role == DOCTOR:
            record.doctor = doctor_profile
        record.created_by = user
        record.save()
        recipient = getattr(record.patient, "user", None)
        if recipient is not None:
            create_notification(
                recipient,
                "Medical record added",
                f"A medical record titled {record.title} is now available.",
                notification_type="record",
            )
        messages.success(request, "Medical record uploaded.")
        return redirect("medical_records")

    return render(
        request,
        "patients/records.html",
        {
            "records": records,
            "form": form,
            "can_upload": role in {PATIENT, DOCTOR, "admin"} or bool(getattr(user, "is_staff", False)),
        },
    )


@role_required()
def ai_assistant(request):
    return render(request, "ai/assistant.html")


@role_required()
def notification_list(request):
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "mark_all":
            count = _mark_notifications_read(request.user)
            if count:
                messages.success(request, f"Marked {count} notifications as read.")
        elif action == "mark_read":
            notification_id = request.POST.get("notification_id")
            count = _mark_notifications_read(request.user, [notification_id])
            if count:
                messages.success(request, "Notification marked as read.")
        return redirect("notification_list")
    return render(
        request,
        "notifications/list.html",
        {
            "notifications": _notifications_for(request.user),
            "unread_count": _unread_notification_count(request.user),
        },
    )
