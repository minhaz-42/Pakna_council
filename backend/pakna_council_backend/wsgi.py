import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "pakna_council_backend.settings")

application = get_wsgi_application()
