from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.accounts.services import USER_FIELDS, create_user_account
from apps.core.permissions import DOCTOR
from apps.doctors.models import Department, DoctorProfile

PROFILE_FIELDS = frozenset({"license_number", "years_experience", "bio", "is_accepting_patients"})


def _split_data(data):
    profile_values = {}
    user_values = {}
    for key, value in data.items():
        if key in PROFILE_FIELDS:
            profile_values[key] = value
        elif key in USER_FIELDS:
            user_values[key] = value
        else:
            raise TypeError(f"Unexpected doctor data: {key}")
    return profile_values, user_values


def _get_department(department):
    if isinstance(department, Department):
        return department
    try:
        return Department.objects.get(pk=department)
    except (Department.DoesNotExist, TypeError, ValueError) as error:
        raise ValidationError({"department": "Select a valid department."}) from error


def _parse_fee(value):
    try:
        fee = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as error:
        raise ValidationError({"consultation_fee": "Enter a valid consultation fee."}) from error
    if fee < 0:
        raise ValidationError({"consultation_fee": "Consultation fee cannot be negative."})
    return fee


def _next_doctor_id():
    number = DoctorProfile.objects.count() + 1
    while DoctorProfile.objects.filter(doctor_id=f"DR-{number:06d}").exists():
        number += 1
    return f"DR-{number:06d}"


@transaction.atomic
def register_doctor(
    email,
    password=None,
    department=None,
    specialization="",
    consultation_fee=0,
    full_name="",
    **profile_data,
):
    profile_values, user_values = _split_data(profile_data)
    department = _get_department(department)
    profile_values.update(
        {
            "department": department,
            "specialization": specialization,
            "consultation_fee": _parse_fee(consultation_fee),
        }
    )

    user = create_user_account(
        email,
        password,
        role=DOCTOR,
        full_name=full_name,
        **user_values,
    )
    DoctorProfile.objects.create(
        user=user,
        doctor_id=_next_doctor_id(),
        **profile_values,
    )
    return user
