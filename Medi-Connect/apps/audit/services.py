import ipaddress
from datetime import date, datetime
from decimal import Decimal

from django.contrib.auth import get_user_model

from .models import AuditLog


def _json_safe(value):
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    return str(value)


def _client_ip(request):
    if request is None:
        return None
    raw_value = getattr(request, "client_ip", None) or getattr(request, "META", {}).get("REMOTE_ADDR")
    if not raw_value:
        return None
    candidate = str(raw_value).split(",")[0].strip()
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return None


def _resolve_actor(actor):
    if actor is None or hasattr(actor, "pk"):
        return actor
    user_model = get_user_model()
    if isinstance(actor, str) and "@" in actor:
        return user_model.objects.filter(email__iexact=actor).first()
    try:
        return user_model.objects.filter(pk=int(actor)).first()
    except (TypeError, ValueError):
        return None


def _resolve_patient(patient):
    if patient is None or hasattr(patient, "pk"):
        return patient
    profile = getattr(patient, "patient_profile", None)
    if profile is not None:
        return profile
    from apps.patients.models import PatientProfile

    try:
        return PatientProfile.objects.filter(pk=int(patient)).first()
    except (TypeError, ValueError):
        return None


def log_action(actor, action, target=None, metadata=None, request=None, patient=None):
    details = _json_safe(dict(metadata or {}))
    patient_obj = _resolve_patient(patient)
    if patient_obj is not None:
        details.setdefault("patient_id", str(patient_obj.pk))

    target_model = ""
    target_id = None
    if target is not None:
        model_meta = getattr(target, "_meta", None)
        if model_meta is not None:
            target_model = f"{model_meta.app_label}.{model_meta.model_name}"
        raw_pk = getattr(target, "pk", target)
        try:
            candidate_id = int(raw_pk)
        except (TypeError, ValueError):
            candidate_id = None
        if candidate_id is not None and candidate_id > 0:
            target_id = candidate_id
        else:
            details.setdefault("target_ref", str(raw_pk))

    return AuditLog.objects.create(
        actor=_resolve_actor(actor),
        action=str(action or "")[:100],
        target_model=target_model,
        target_id=target_id,
        patient=patient_obj,
        metadata=details,
        ip_address=_client_ip(request),
    )
