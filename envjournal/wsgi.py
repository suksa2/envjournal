"""WSGI-конфигурация проекта АС «Журнал замеров»."""
import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "envjournal.settings")

application = get_wsgi_application()
