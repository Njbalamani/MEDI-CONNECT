from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.appointments.models import Appointment
from apps.audit.models import AuditLog
from apps.billing.models import Invoice, Payment
from apps.doctors.models import AppointmentSlot, Department, DoctorProfile, DoctorSchedule
from apps.notifications.models import Notification
from apps.patients.models import MedicalRecord, PatientProfile
from apps.prescriptions.models import Prescription, PrescriptionItem


class UserSerializer(serializers.ModelSerializer):
    full_name = serializers.SerializerMethodField()

    class Meta:
        model = get_user_model()
        fields = (
            "id",
            "email",
            "first_name",
            "last_name",
            "full_name",
            "role",
            "phone",
            "is_verified",
            "date_of_birth",
            "address",
        )
        read_only_fields = ("id", "email", "role", "is_verified")
        extra_kwargs = {
            "date_of_birth": {"write_only": True, "required": False},
            "address": {"write_only": True, "required": False},
        }

    @extend_schema_field(serializers.CharField())
    def get_full_name(self, obj):
        return obj.get_full_name() or str(obj.email)


class DepartmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Department
        fields = ("id", "name", "code", "description")


class PatientProfileSerializer(serializers.ModelSerializer):
    user = UserSerializer(read_only=True)
    user_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = PatientProfile
        fields = (
            "id",
            "patient_id",
            "user",
            "user_id",
            "emergency_contact_name",
            "emergency_contact_phone",
            "insurance_provider",
            "insurance_number",
            "blood_group",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "patient_id", "user", "user_id", "created_at", "updated_at")


class DoctorProfileSerializer(serializers.ModelSerializer):
    department = DepartmentSerializer(read_only=True)
    full_name = serializers.SerializerMethodField()

    class Meta:
        model = DoctorProfile
        fields = (
            "id",
            "doctor_id",
            "full_name",
            "specialization",
            "department",
            "consultation_fee",
            "years_experience",
            "bio",
            "is_accepting_patients",
            "created_at",
        )
        read_only_fields = ("id", "doctor_id", "full_name", "department", "created_at")

    @extend_schema_field(serializers.CharField())
    def get_full_name(self, obj):
        return obj.user.get_full_name() or str(obj.user.email)


class DoctorScheduleSerializer(serializers.ModelSerializer):
    doctor = serializers.PrimaryKeyRelatedField(read_only=True)
    weekday_display = serializers.CharField(source="get_weekday_display", read_only=True)

    class Meta:
        model = DoctorSchedule
        fields = (
            "id",
            "doctor",
            "weekday",
            "weekday_display",
            "start_time",
            "end_time",
            "slot_duration_minutes",
            "is_active",
        )
        read_only_fields = ("id", "doctor", "weekday_display")

    def validate(self, attrs):
        instance = self.instance
        start_time = attrs.get("start_time", instance.start_time if instance else None)
        end_time = attrs.get("end_time", instance.end_time if instance else None)
        duration = attrs.get("slot_duration_minutes", instance.slot_duration_minutes if instance else None)
        if start_time and end_time and end_time <= start_time:
            raise serializers.ValidationError({"end_time": "End time must be after start time."})
        if duration is not None and duration <= 0:
            raise serializers.ValidationError({"slot_duration_minutes": "Slot duration must be greater than zero."})
        return attrs


class AppointmentSlotSerializer(serializers.ModelSerializer):
    doctor = DoctorProfileSerializer(read_only=True)
    doctor_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = AppointmentSlot
        fields = ("id", "doctor", "doctor_id", "date", "start_time", "end_time", "is_available")
        read_only_fields = ("id", "doctor", "doctor_id", "date", "start_time", "end_time", "is_available")


class AppointmentSerializer(serializers.ModelSerializer):
    patient = PatientProfileSerializer(read_only=True)
    doctor = DoctorProfileSerializer(read_only=True)
    slot = AppointmentSlotSerializer(read_only=True)
    doctor_id = serializers.PrimaryKeyRelatedField(
        source="doctor",
        queryset=DoctorProfile.objects.all(),
        write_only=True,
    )
    slot_id = serializers.PrimaryKeyRelatedField(
        source="slot",
        queryset=AppointmentSlot.objects.all(),
        write_only=True,
    )
    reason = serializers.CharField(write_only=True, required=False, allow_blank=True, max_length=2000)
    date = serializers.DateField(read_only=True)
    start_time = serializers.TimeField(read_only=True)
    end_time = serializers.TimeField(read_only=True)

    class Meta:
        model = Appointment
        fields = (
            "id",
            "patient",
            "doctor",
            "doctor_id",
            "slot",
            "slot_id",
            "status",
            "reason",
            "date",
            "start_time",
            "end_time",
            "created_at",
            "updated_at",
            "cancelled_at",
        )
        read_only_fields = (
            "id",
            "patient",
            "doctor",
            "slot",
            "status",
            "date",
            "start_time",
            "end_time",
            "created_at",
            "updated_at",
            "cancelled_at",
        )

    def validate(self, attrs):
        doctor = attrs.get("doctor")
        slot = attrs.get("slot")
        if doctor is not None and slot is not None and slot.doctor_id != doctor.pk:
            raise serializers.ValidationError({"slot_id": "Slot does not belong to the selected doctor."})
        return attrs


class AppointmentRescheduleSerializer(serializers.Serializer):
    slot_id = serializers.PrimaryKeyRelatedField(queryset=AppointmentSlot.objects.all())


class AppointmentCancelSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, max_length=500)


class MedicalRecordSerializer(serializers.ModelSerializer):
    patient = PatientProfileSerializer(read_only=True)
    doctor = DoctorProfileSerializer(read_only=True)
    created_by = UserSerializer(read_only=True)
    patient_id = serializers.PrimaryKeyRelatedField(
        source="patient",
        queryset=PatientProfile.objects.all(),
        write_only=True,
    )
    doctor_id = serializers.PrimaryKeyRelatedField(
        source="doctor",
        queryset=DoctorProfile.objects.all(),
        write_only=True,
        required=False,
        allow_null=True,
    )

    class Meta:
        model = MedicalRecord
        fields = (
            "id",
            "patient",
            "patient_id",
            "doctor",
            "doctor_id",
            "title",
            "record_type",
            "description",
            "record_date",
            "document",
            "created_by",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "patient", "doctor", "created_by", "created_at", "updated_at")


class PrescriptionItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = PrescriptionItem
        fields = ("id", "medicine_name", "dosage", "frequency", "duration_days", "instructions")
        read_only_fields = ("id",)


class PrescriptionSerializer(serializers.ModelSerializer):
    patient = PatientProfileSerializer(read_only=True)
    doctor = DoctorProfileSerializer(read_only=True)
    appointment = AppointmentSerializer(read_only=True)
    items = PrescriptionItemSerializer(many=True, required=False)
    patient_id = serializers.PrimaryKeyRelatedField(
        source="patient",
        queryset=PatientProfile.objects.all(),
        write_only=True,
    )
    appointment_id = serializers.PrimaryKeyRelatedField(
        source="appointment",
        queryset=Appointment.objects.all(),
        write_only=True,
        required=False,
        allow_null=True,
    )
    pdf_url = serializers.SerializerMethodField()

    class Meta:
        model = Prescription
        fields = (
            "id",
            "patient",
            "patient_id",
            "doctor",
            "appointment",
            "appointment_id",
            "clinical_summary",
            "follow_up_date",
            "issued_at",
            "items",
            "pdf_file",
            "pdf_url",
        )
        read_only_fields = ("id", "doctor", "appointment", "issued_at", "pdf_file", "pdf_url")

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_pdf_url(self, obj):
        request = self.context.get("request")
        if not obj.pdf_file or request is None:
            return None
        return request.build_absolute_uri(obj.pdf_file.url)

    def validate_items(self, value):
        if not value:
            raise serializers.ValidationError("At least one prescription item is required.")
        return value


class InvoiceSerializer(serializers.ModelSerializer):
    patient = PatientProfileSerializer(read_only=True)
    appointment = AppointmentSerializer(read_only=True)

    class Meta:
        model = Invoice
        fields = (
            "id",
            "invoice_number",
            "patient",
            "appointment",
            "issue_date",
            "due_date",
            "consultation_fee",
            "tax_amount",
            "discount_amount",
            "total_amount",
            "status",
            "notes",
        )
        read_only_fields = (
            "id",
            "invoice_number",
            "patient",
            "appointment",
            "issue_date",
            "due_date",
            "consultation_fee",
            "tax_amount",
            "discount_amount",
            "total_amount",
            "status",
            "notes",
        )


class PaymentSerializer(serializers.ModelSerializer):
    invoice = serializers.PrimaryKeyRelatedField(read_only=True)

    class Meta:
        model = Payment
        fields = (
            "id",
            "invoice",
            "provider",
            "razorpay_order_id",
            "amount",
            "status",
            "method",
            "paid_at",
            "created_at",
        )
        read_only_fields = (
            "id",
            "invoice",
            "provider",
            "razorpay_order_id",
            "amount",
            "status",
            "method",
            "paid_at",
            "created_at",
        )


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ("id", "title", "body", "category", "is_read", "related_url", "created_at")
        read_only_fields = ("id", "title", "body", "category", "related_url", "created_at")


class AuditLogSerializer(serializers.ModelSerializer):
    actor = UserSerializer(read_only=True)
    patient = PatientProfileSerializer(read_only=True)

    class Meta:
        model = AuditLog
        fields = (
            "id",
            "actor",
            "action",
            "target_model",
            "target_id",
            "patient",
            "metadata",
            "ip_address",
            "created_at",
        )
        read_only_fields = (
            "id",
            "actor",
            "action",
            "target_model",
            "target_id",
            "patient",
            "metadata",
            "ip_address",
            "created_at",
        )


class RegisterPatientSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(write_only=True, min_length=8, style={"input_type": "password"})
    full_name = serializers.CharField(required=False, allow_blank=True, max_length=255)
    first_name = serializers.CharField(required=False, allow_blank=True, max_length=150)
    last_name = serializers.CharField(required=False, allow_blank=True, max_length=150)
    phone = serializers.CharField(required=False, allow_blank=True, max_length=30)
    date_of_birth = serializers.DateField(required=False, allow_null=True)
    address = serializers.CharField(required=False, allow_blank=True)
    emergency_contact_name = serializers.CharField(required=False, allow_blank=True, max_length=150)
    emergency_contact_phone = serializers.CharField(required=False, allow_blank=True, max_length=30)
    insurance_provider = serializers.CharField(required=False, allow_blank=True, max_length=150)
    insurance_number = serializers.CharField(required=False, allow_blank=True, max_length=100)
    blood_group = serializers.CharField(required=False, allow_blank=True, max_length=10)

    def validate_email(self, value):
        user_model = get_user_model()
        if user_model.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return value

    def validate_password(self, value):
        validate_password(value)
        return value

    def create(self, validated_data):
        from apps.patients.services import register_patient

        data = dict(validated_data)
        password = data.pop("password")
        email = data.pop("email")
        full_name = data.pop("full_name", "")
        return register_patient(email=email, password=password, full_name=full_name, **data)


class RegisterDoctorSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(write_only=True, min_length=8, style={"input_type": "password"})
    full_name = serializers.CharField(required=False, allow_blank=True, max_length=255)
    first_name = serializers.CharField(required=False, allow_blank=True, max_length=150)
    last_name = serializers.CharField(required=False, allow_blank=True, max_length=150)
    phone = serializers.CharField(required=False, allow_blank=True, max_length=30)
    date_of_birth = serializers.DateField(required=False, allow_null=True)
    address = serializers.CharField(required=False, allow_blank=True)
    department = serializers.PrimaryKeyRelatedField(queryset=Department.objects.all())
    specialization = serializers.CharField(max_length=150)
    license_number = serializers.CharField(max_length=100)
    consultation_fee = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0)
    years_experience = serializers.IntegerField(required=False, min_value=0, default=0)
    bio = serializers.CharField(required=False, allow_blank=True)
    is_accepting_patients = serializers.BooleanField(required=False, default=True)

    def validate_email(self, value):
        user_model = get_user_model()
        if user_model.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return value

    def validate_license_number(self, value):
        if DoctorProfile.objects.filter(license_number__iexact=value).exists():
            raise serializers.ValidationError("A doctor with this license number already exists.")
        return value

    def validate_password(self, value):
        validate_password(value)
        return value

    def create(self, validated_data):
        from apps.doctors.services import register_doctor

        data = dict(validated_data)
        password = data.pop("password")
        email = data.pop("email")
        full_name = data.pop("full_name", "")
        data["department"] = data["department"].pk
        return register_doctor(email=email, password=password, full_name=full_name, **data)


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(write_only=True, style={"input_type": "password"})

    def validate(self, attrs):
        request = self.context.get("request")
        user = authenticate(request=request, username=attrs["email"], password=attrs["password"])
        if user is None or not user.is_active:
            raise serializers.ValidationError("Invalid email or password.")
        attrs["user"] = user
        return attrs


class AISerializer(serializers.Serializer):
    message = serializers.CharField(max_length=4000, trim_whitespace=True)


class ReportSerializer(serializers.Serializer):
    patients = serializers.IntegerField()
    doctors = serializers.IntegerField()
    appointments = serializers.IntegerField()
    revenue = serializers.DecimalField(max_digits=14, decimal_places=2)
    monthly_appointments = serializers.ListField(child=serializers.DictField())
