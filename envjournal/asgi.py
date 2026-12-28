"""ASGI-конфигурация проекта АС «Журнал замеров»."""
import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "envjournal.settings")

application = get_asgi_application()
