from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.accounts.managers import UserManager
from apps.core.permissions import ADMIN, DOCTOR, PATIENT, RECEPTION, ROLE_CHOICES, STAFF


class User(AbstractUser):
    PATIENT = PATIENT
    DOCTOR = DOCTOR
    ADMIN = ADMIN
    RECEPTION = RECEPTION
    STAFF = STAFF
    ROLE_CHOICES = ROLE_CHOICES

    username = None
    email = models.EmailField(_("email address"), unique=True)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=PATIENT)
    phone = models.CharField(max_length=30, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    address = models.TextField(blank=True)
    is_verified = models.BooleanField(default=False)

    objects = UserManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = []

    class Meta:
        ordering = ("email",)

    def __str__(self):
        return self.email

    def clean(self):
        super().clean()
        if self.email:
            self.email = self.__class__.objects.normalize_email(self.email).strip().lower()
