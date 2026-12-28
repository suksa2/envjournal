"""Доступ к данным журнала: выборки, поиск и фильтрация."""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from django.db.models import Q
from django.utils import timezone

from .models import Measurement


@dataclass
class JournalFilter:
    """Параметры отбора записей журнала."""

    place_id: int | None = None
    date_from: date | None = None
    date_to: date | None = None
    temperature: str | None = None
    pressure: str | None = None
    t_min: str | None = None
    t_max: str | None = None
    p_min: str | None = None
    p_max: str | None = None
    status: str = "all"          # all | normal | exceeded
    include_deleted: bool = False

    def is_empty(self) -> bool:
        return not any([
            self.place_id, self.date_from, self.date_to, self.temperature,
            self.pressure, self.t_min, self.t_max, self.p_min, self.p_max,
        ]) and self.status == "all"


def _to_decimal(value):
    if value in (None, ""):
        return None
    try:
        return str(value).replace(",", ".").strip()
    except AttributeError:  # pragma: no cover
        return None


def period_bounds(date_from: date | None, date_to: date | None):
    """Границы периода [начало, конец): конечная дата включается целиком."""
    tz = timezone.get_current_timezone()
    start = None
    end = None
    if date_from:
        start = timezone.make_aware(datetime.combine(date_from, time.min), tz)
    if date_to:
        end = timezone.make_aware(datetime.combine(date_to + timedelta(days=1), time.min), tz)
    return start, end


def journal_queryset(flt: JournalFilter):
    queryset = Measurement.objects.select_related(
        "place", "limit_version", "exceedance"
    )
    if not flt.include_deleted:
        queryset = queryset.filter(is_deleted=False)
    if flt.place_id:
        queryset = queryset.filter(place_id=flt.place_id)

    start, end = period_bounds(flt.date_from, flt.date_to)
    if start:
        queryset = queryset.filter(measured_at__gte=start)
    if end:
        queryset = queryset.filter(measured_at__lt=end)

    if flt.temperature not in (None, ""):
        queryset = queryset.filter(temperature=_to_decimal(flt.temperature))
    if flt.pressure not in (None, ""):
        queryset = queryset.filter(pressure=_to_decimal(flt.pressure))

    if _to_decimal(flt.t_min) is not None:
        queryset = queryset.filter(temperature__gte=_to_decimal(flt.t_min))
    if _to_decimal(flt.t_max) is not None:
        queryset = queryset.filter(temperature__lte=_to_decimal(flt.t_max))
    if _to_decimal(flt.p_min) is not None:
        queryset = queryset.filter(pressure__gte=_to_decimal(flt.p_min))
    if _to_decimal(flt.p_max) is not None:
        queryset = queryset.filter(pressure__lte=_to_decimal(flt.p_max))

    if flt.status == "exceeded":
        queryset = queryset.filter(
            Q(exceedance__t_exceeded=True) | Q(exceedance__p_exceeded=True)
        )
    elif flt.status == "normal":
        queryset = queryset.exclude(
            Q(exceedance__t_exceeded=True) | Q(exceedance__p_exceeded=True)
        )
    return queryset.order_by("-measured_at", "-id")


def period_measurements(place_id, start, end):
    """Активные замеры выбранного места за период [start, end)."""
    queryset = Measurement.objects.filter(is_deleted=False)
    if place_id:
        queryset = queryset.filter(place_id=place_id)
    if start:
        queryset = queryset.filter(measured_at__gte=start)
    if end:
        queryset = queryset.filter(measured_at__lt=end)
    return queryset.select_related("place", "limit_version", "exceedance").order_by(
        "measured_at", "id"
    )


def journal_summary(queryset) -> dict:
    """Сводка по выборке для верхней части экрана журнала."""
    total = queryset.count()
    exceeded = queryset.filter(
        Q(exceedance__t_exceeded=True) | Q(exceedance__p_exceeded=True)
    ).count()
    return {
        "total": total,
        "exceeded": exceeded,
        "normal": total - exceeded,
    }
