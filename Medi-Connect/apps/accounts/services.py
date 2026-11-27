from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction

from apps.core.permissions import PATIENT

USER_FIELDS = frozenset({"first_name", "last_name", "phone", "date_of_birth", "address", "is_verified"})


def split_full_name(full_name):
    parts = (full_name or "").strip().split(None, 1)
    return parts[0] if parts else "", parts[1] if len(parts) > 1 else ""


@transaction.atomic
def create_user_account(email, password=None, role=PATIENT, full_name="", **extra):
    user_model = get_user_model()
    normalized_email = user_model.objects.normalize_email(email).strip().lower()
    if not normalized_email:
        raise ValidationError({"email": "Email address is required."})
    if user_model.objects.filter(email__iexact=normalized_email).exists():
        raise ValidationError({"email": "A user with this email already exists."})

    values = dict(extra)
    first_name, last_name = split_full_name(full_name)
    values.setdefault("first_name", first_name)
    values.setdefault("last_name", last_name)
    values.setdefault("role", role)
    return user_model.objects.create_user(normalized_email, password, **values)


def mark_verified(user):
    user.is_verified = True
    user.save(update_fields=["is_verified"])
    return user
