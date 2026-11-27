from django.db import transaction

from apps.accounts.services import USER_FIELDS, create_user_account
from apps.core.permissions import PATIENT
from apps.patients.models import PatientProfile

PROFILE_FIELDS = frozenset(
    {
        "emergency_contact_name",
        "emergency_contact_phone",
        "insurance_provider",
        "insurance_number",
        "blood_group",
    }
)


def _split_data(data):
    profile_values = {}
    user_values = {}
    for key, value in data.items():
        if key in PROFILE_FIELDS:
            profile_values[key] = value
        elif key in USER_FIELDS:
            user_values[key] = value
        else:
            raise TypeError(f"Unexpected patient data: {key}")
    return profile_values, user_values


def _next_patient_id():
    number = PatientProfile.objects.count() + 1
    while PatientProfile.objects.filter(patient_id=f"PT-{number:06d}").exists():
        number += 1
    return f"PT-{number:06d}"


@transaction.atomic
def register_patient(email, password=None, full_name="", **profile_data):
    profile_values, user_values = _split_data(profile_data)
    user = create_user_account(
        email,
        password,
        role=PATIENT,
        full_name=full_name,
        **user_values,
    )
    PatientProfile.objects.create(
        user=user,
        patient_id=_next_patient_id(),
        **profile_values,
    )
    return user
