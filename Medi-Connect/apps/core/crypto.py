import base64
import hashlib

from django.conf import settings


def _get_secret():
    return getattr(settings, "MEDICONNECT", {}).get("ENCRYPTION_KEY")


def _get_fernet(secret):
    from cryptography.fernet import Fernet

    secret_bytes = secret.encode("utf-8") if isinstance(secret, str) else bytes(secret)
    key = base64.urlsafe_b64encode(hashlib.sha256(secret_bytes).digest())
    return Fernet(key)


def encrypt_sensitive(value):
    secret = _get_secret()
    if not secret or value is None:
        return value
    token = _get_fernet(secret).encrypt(str(value).encode("utf-8"))
    return token.decode("utf-8")


def decrypt_sensitive(value):
    secret = _get_secret()
    if not secret or value is None:
        return value
    from cryptography.fernet import InvalidToken

    token = value.encode("utf-8") if isinstance(value, str) else value
    try:
        return _get_fernet(secret).decrypt(token).decode("utf-8")
    except (InvalidToken, TypeError, ValueError):
        return value
