#!/usr/bin/env python
"""Утилита командной строки Django для АС «Журнал замеров»."""
import os
import sys


def main():
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "envjournal.settings")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:  # pragma: no cover
        raise ImportError(
            "Не удалось импортировать Django. Убедитесь, что зависимости установлены: "
            "pip install -r requirements.txt"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
