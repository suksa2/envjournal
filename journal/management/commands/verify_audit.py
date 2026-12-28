"""Команда периодической проверки целостности истории изменений."""
from django.core.management.base import BaseCommand

from journal.audit import verify_chain


def _write(stream, text, style=None):
    """Пишет строку в поток, не падая на кодовой странице консоли."""
    decorated = style(text) if style else text
    try:
        stream.write(decorated)
    except UnicodeEncodeError:
        stream.write(decorated.encode("ascii", "replace").decode("ascii"))


class Command(BaseCommand):
    help = "Проверяет цепочку хешей истории изменений и сохраняет результат."

    def handle(self, *args, **options):
        result = verify_chain()
        style = self.style.SUCCESS if result.is_valid else self.style.ERROR
        message = (
            f"Проверка истории: событий {result.event_count}, "
            f"вершина {result.head_id}, результат — "
            f"{'целостность подтверждена' if result.is_valid else 'обнаружено нарушение'}."
        )
        _write(self.stdout, message, style)
        _write(self.stdout, result.diagnostic)