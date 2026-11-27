def _client_ip(request):
    if request is None:
        return None
    ip_address = getattr(request, "client_ip", None)
    if ip_address:
        return ip_address
    return getattr(request, "META", {}).get("REMOTE_ADDR") or None


def _identifier(value):
    if value is None:
        return None
    return str(getattr(value, "pk", value))


def log_action(actor, action, target=None, metadata=None, request=None, patient=None):
    from apps.audit.models import AuditLog

    details = dict(metadata or {})
    ip_address = _client_ip(request)
    patient_id = _identifier(patient)

    if ip_address:
        details["ip_address"] = ip_address
    if patient_id is not None:
        details["patient_id"] = patient_id
    if target is not None:
        details.setdefault("target_id", _identifier(target))

    fields = None
    model_meta = getattr(AuditLog, "_meta", None)
    get_fields = getattr(model_meta, "get_fields", None) if model_meta is not None else None
    if callable(get_fields):
        model_fields = get_fields()
        if isinstance(model_fields, (list, tuple)):
            fields = {field.name for field in model_fields}

    kwargs = {"actor": actor, "action": action, "target": target, "metadata": details}
    if fields is None:
        if ip_address:
            kwargs["ip_address"] = ip_address
        if patient is not None:
            kwargs["patient"] = patient
            kwargs["patient_id"] = patient_id
    else:
        if "target" not in fields:
            kwargs.pop("target")
        if ip_address and "ip_address" in fields:
            kwargs["ip_address"] = ip_address
        if patient is not None and "patient" in fields:
            kwargs["patient"] = patient
        if target is not None and "target_model" in fields:
            model_meta = getattr(target, "_meta", None)
            if model_meta is not None:
                kwargs["target_model"] = f"{model_meta.app_label}.{model_meta.model_name}"
        if target is not None and "target_id" in fields:
            target_pk = _identifier(target)
            if target_pk is not None and str(target_pk).isdigit():
                kwargs["target_id"] = int(target_pk)

    return AuditLog.objects.create(**kwargs)
