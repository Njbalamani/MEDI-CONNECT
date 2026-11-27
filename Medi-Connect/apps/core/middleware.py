from uuid import uuid4

from django.conf import settings
from django.utils.deprecation import MiddlewareMixin


class RequestContextMiddleware(MiddlewareMixin):
    def process_request(self, request):
        request.request_id = request.META.get("HTTP_X_REQUEST_ID") or str(uuid4())
        request.client_ip = request.META.get("REMOTE_ADDR") or ""


class SecurityHeadersMiddleware(MiddlewareMixin):
    def process_response(self, request, response):
        headers = {
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": getattr(settings, "SECURE_REFERRER_POLICY", "same-origin"),
            "X-Frame-Options": getattr(settings, "X_FRAME_OPTIONS", "DENY"),
            "Permissions-Policy": (
                "accelerometer=(), camera=(), geolocation=(), gyroscope=(), "
                "magnetometer=(), microphone=(), payment=(), usb=()"
            ),
        }
        for name, value in headers.items():
            if name not in response:
                response[name] = value
        request_id = getattr(request, "request_id", None)
        if not request_id:
            request_id = request.META.get("HTTP_X_REQUEST_ID") or str(uuid4())
        response["X-Request-ID"] = request_id
        return response
