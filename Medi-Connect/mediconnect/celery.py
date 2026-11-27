from celery import Celery
import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "mediconnect.settings")

app = Celery("mediconnect")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
