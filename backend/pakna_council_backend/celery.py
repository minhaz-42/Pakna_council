import os
from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "pakna_council_backend.settings")
app = Celery("pakna_council_backend")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
