"""Демонстрация обнаружения подмены в истории изменений.

Скрипт по очереди:
  1) проверяет цепочку — история целостна;
  2) изменяет событие напрямую в базе в обход приложения;
  3) повторяет проверку — фиксируется нарушение;
  4) возвращает исходное значение и подтверждает восстановление целостности.

База остаётся в согласованном состоянии, а результаты всех трёх проверок
сохраняются в таблице integrity_checks и видны на экране «Целостность истории».
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "envjournal.settings")

if os.name == "nt":
    os.system("chcp 65001 >nul")
for stream in (sys.stdout, sys.stderr):
    try:
        stream.reconfigure(encoding="utf-8")
    except Exception:
        pass

import django  # noqa: E402

django.setup()

from journal.audit import verify_chain  # noqa: E402
from journal.models import ChangeHistory  # noqa: E402


def show(title):
    print()
    print("-" * 66)
    print(title)
    print("-" * 66)


def main():
    event = ChangeHistory.objects.order_by("id").first()
    if event is None:
        print("История изменений пуста. Сначала создайте демонстрационные данные:")
        print("  .venv\\Scripts\\python.exe manage.py seed_demo")
        return 1

    print("=" * 66)
    print("  Демонстрация контроля целостности истории изменений")
    print("=" * 66)
    print(f"Контрольное событие: № {event.pk}, операция {event.get_operation_display()}, "
          f"автор «{event.actor_name_snapshot}»")

    show("Шаг 1. Проверка до подмены")
    first = verify_chain()
    print(f"Результат: {'целостность подтверждена' if first.is_valid else 'нарушение'}")
    print(first.diagnostic)

    original = event.actor_name_snapshot
    show("Шаг 2. Подмена автора события напрямую в базе (в обход приложения)")
    ChangeHistory.objects.filter(pk=event.pk).update(actor_name_snapshot="подменённый автор")
    print(f"Поле actor_name_snapshot события № {event.pk} изменено на «подменённый автор».")

    show("Шаг 3. Повторная проверка")
    second = verify_chain()
    print(f"Результат: {'целостность подтверждена' if second.is_valid else 'обнаружено нарушение'}")
    print(second.diagnostic)

    show("Шаг 4. Возврат исходного значения и восстановление цепочки")
    ChangeHistory.objects.filter(pk=event.pk).update(actor_name_snapshot=original)
    third = verify_chain()
    print(f"Результат: {'целостность подтверждена' if third.is_valid else 'нарушение'}")
    print(third.diagnostic)

    print()
    print("Все три результата сохранены в таблице проверок: экран «Целостность истории».")
    return 0 if (first.is_valid and not second.is_valid and third.is_valid) else 1


if __name__ == "__main__":
    sys.exit(main())
