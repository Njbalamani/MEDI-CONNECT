PATIENT = "patient"
DOCTOR = "doctor"
ADMIN = "admin"
RECEPTION = "reception"
STAFF = "staff"

ROLE_CHOICES = (
    (PATIENT, "Patient"),
    (DOCTOR, "Doctor"),
    (ADMIN, "Admin"),
    (RECEPTION, "Reception"),
    (STAFF, "Staff"),
)

STAFF_ROLES = frozenset({ADMIN, RECEPTION, STAFF})


def get_role(user):
    return getattr(user, "role", None)


def has_role(user, *roles):
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    return get_role(user) in frozenset(roles)


def is_patient(user):
    return has_role(user, PATIENT)


def is_doctor(user):
    return has_role(user, DOCTOR)


def is_admin(user):
    return has_role(user, ADMIN)


def is_staff_member(user):
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    return get_role(user) in STAFF_ROLES or bool(getattr(user, "is_staff", False))
