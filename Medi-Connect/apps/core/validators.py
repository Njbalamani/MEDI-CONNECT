from django.conf import settings
from django.core.exceptions import ValidationError

ALLOWED_EXTENSIONS = frozenset({"pdf", "png", "jpg", "jpeg", "doc", "docx"})
CONTENT_SIGNATURES = {
    "pdf": (b"%PDF-",),
    "png": (b"\x89PNG\r\n\x1a\n",),
    "jpg": (b"\xff\xd8\xff",),
    "jpeg": (b"\xff\xd8\xff",),
    "doc": (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",),
    "docx": (b"PK\x03\x04",),
}


def validate_document(value):
    name = getattr(value, "name", None) or (value if isinstance(value, str) else "")
    extension = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if extension not in ALLOWED_EXTENSIONS:
        raise ValidationError("Unsupported file type. Allowed: PDF, PNG, JPG, JPEG, DOC, DOCX.")

    signatures = CONTENT_SIGNATURES[extension]
    reader = getattr(value, "read", None)
    if callable(reader):
        try:
            position = value.tell()
            header = reader(max(len(signature) for signature in signatures))
            value.seek(position)
        except (OSError, ValueError, AttributeError):
            raise ValidationError("Unable to inspect file content.")
        if not any(header.startswith(signature) for signature in signatures):
            raise ValidationError("File content does not match its extension.")

    try:
        size = getattr(value, "size", None)
    except (OSError, ValueError):
        raise ValidationError("Unable to determine file size.")
    if size is None:
        return
    try:
        size = int(size)
    except (TypeError, ValueError):
        raise ValidationError("Unable to determine file size.")
    if size > settings.FILE_UPLOAD_MAX_MEMORY_SIZE:
        raise ValidationError("File is too large.")
