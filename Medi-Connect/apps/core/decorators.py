from functools import wraps
from urllib.parse import urlencode

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect

from apps.core.permissions import ADMIN, DOCTOR, PATIENT, STAFF_ROLES, get_role


def _redirect_to_login(request):
    login_url = getattr(settings, "LOGIN_URL", "/accounts/login/")
    query = urlencode({"next": request.get_full_path()})
    return redirect(f"{login_url}?{query}")


def role_required(*roles):
    allowed_roles = frozenset(roles)

    def decorator(view_func):
        @wraps(view_func)
        def wrapped(request, *args, **kwargs):
            user = getattr(request, "user", None)
            if user is None or not getattr(user, "is_authenticated", False):
                return _redirect_to_login(request)
            if allowed_roles and get_role(user) not in allowed_roles:
                raise PermissionDenied
            return view_func(request, *args, **kwargs)

        return wrapped

    return decorator


patient_only = role_required(PATIENT)
doctor_only = role_required(DOCTOR)
admin_only = role_required(ADMIN)
staff_only = role_required(*STAFF_ROLES)
