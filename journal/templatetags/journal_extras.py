"""Шаблонные фильтры журнала замеров."""
from decimal import Decimal

from django import template

register = template.Library()


@register.filter
def num(value):
    """Число с отброшенными незначащими нулями: 24.500 -> 24.5."""
    if value is None or value == "":
        return "—"
    try:
        number = Decimal(str(value))
    except Exception:
        return value
    text = f"{number:.3f}".rstrip("0").rstrip(".")
    return text or "0"


@register.filter
def signed(value):
    """Число со знаком для таблицы истории."""
    if value is None:
        return "—"
    try:
        number = Decimal(str(value))
    except Exception:
        return value
    prefix = "+" if number > 0 else ""
    return prefix + f"{number:.3f}".rstrip("0").rstrip(".")


@register.filter
def shorthash(value):
    if not value:
        return "—"
    return f"{value[:10]}…"


@register.filter
def dict_get(mapping, key):
    if hasattr(mapping, "get"):
        return mapping.get(key)
    return None


@register.filter
def badge_for_status(status):
    return {"Норма": "badge-ok", "Превышение": "badge-danger", "Удалён": "badge-muted"}.get(
        status, "badge-muted"
    )


@register.filter
def op_badge(operation):
    return {
        "CREATE": "badge-ok", "UPDATE": "badge-info", "DELETE": "badge-danger",
    }.get(operation, "badge-muted")
