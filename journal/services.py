"""Регистрация и изменение замеров: проверка ввода, диапазоны, превышения.

Прикладные правила раздела 2.5.3 курсовой работы:
  * дата и время заполняются автоматически и могут быть уточнены вручную;
  * выход значения за допустимый диапазон требует явного подтверждения;
  * превышение регистрируется, если значение выше порога; равенство порогу
    превышением не считается;
  * подтверждение диапазона относится к текущей версии значений и
    сбрасывается, если после исправления оба значения вернулись в диапазон;
  * изменение проверяет исходную версию записи (защита от устаревшей формы).
"""
from dataclasses import dataclass
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .audit import append_event, measurement_snapshot
from .models import (Exceedance, LimitVersion, Measurement, MeasurementPlace,
                     Operation)


class RangeConfirmationRequired(Exception):
    """Значение выходит за допустимый диапазон и требует подтверждения."""

    def __init__(self, limit_version: LimitVersion, temperature, pressure):
        self.limit_version = limit_version
        self.temperature = temperature
        self.pressure = pressure
        super().__init__("Значения выходят за пределы допустимого диапазона.")


class StaleRecord(Exception):
    """Форма содержит устаревшую версию записи."""


@dataclass
class RangeCheck:
    limit_version: LimitVersion
    temperature: Decimal
    pressure: Decimal
    t_in_range: bool
    p_in_range: bool
    t_exceeded: bool
    p_exceeded: bool

    @property
    def out_of_range(self) -> bool:
        return not (self.t_in_range and self.p_in_range)

    @property
    def has_exceedance(self) -> bool:
        return self.t_exceeded or self.p_exceeded

    @property
    def out_of_range_values(self) -> list[str]:
        values = []
        if not self.t_in_range:
            values.append("температура")
        if not self.p_in_range:
            values.append("давление")
        return values

    def as_dict(self) -> dict:
        return {
            "t_in_range": self.t_in_range,
            "p_in_range": self.p_in_range,
            "t_exceeded": self.t_exceeded,
            "p_exceeded": self.p_exceeded,
            "t_min": str(self.limit_version.t_min),
            "t_max": str(self.limit_version.t_max),
            "p_min": str(self.limit_version.p_min),
            "p_max": str(self.limit_version.p_max),
            "t_threshold": str(self.limit_version.t_threshold),
            "p_threshold": str(self.limit_version.p_threshold),
        }


def check_values(limit_version: LimitVersion, temperature: Decimal,
                 pressure: Decimal) -> RangeCheck:
    """Сравнивает значения с диапазоном и порогами применённой версии норм."""
    return RangeCheck(
        limit_version=limit_version,
        temperature=temperature,
        pressure=pressure,
        t_in_range=limit_version.temperature_in_range(temperature),
        p_in_range=limit_version.pressure_in_range(pressure),
        t_exceeded=limit_version.temperature_exceeded(temperature),
        p_exceeded=limit_version.pressure_exceeded(pressure),
    )


def active_limit_version(place: MeasurementPlace) -> LimitVersion:
    version = place.current_limit_version()
    if version is None:
        raise LimitVersion.DoesNotExist(
            f"Для места «{place}» не заданы допустимые диапазоны и пороги."
        )
    return version


def limit_version_for(place: MeasurementPlace, previous: LimitVersion | None = None):
    """Версия норм для записи: действующая для места."""
    if previous is not None and previous.place_id == place.pk:
        return previous
    return active_limit_version(place)


def _sync_exceedance(measurement: Measurement, check: RangeCheck) -> None:
    if check.has_exceedance:
        Exceedance.objects.update_or_create(
            measurement=measurement,
            defaults={
                "t_exceeded": check.t_exceeded,
                "p_exceeded": check.p_exceeded,
                "detected_at": timezone.now(),
            },
        )
    else:
        Exceedance.objects.filter(measurement=measurement).delete()


@transaction.atomic
def create_measurement(*, actor, place: MeasurementPlace, measured_at, temperature,
                       pressure, confirm_range: bool = False) -> Measurement:
    """Регистрирует замер, запись о превышении и событие истории."""
    limit_version = active_limit_version(place)
    check = check_values(limit_version, temperature, pressure)
    if check.out_of_range and not confirm_range:
        raise RangeConfirmationRequired(limit_version, temperature, pressure)

    measurement = Measurement.objects.create(
        place=place,
        limit_version=limit_version,
        measured_at=measured_at or timezone.now(),
        temperature=temperature,
        pressure=pressure,
        range_confirmed=bool(check.out_of_range and confirm_range),
        version_no=1,
    )
    _sync_exceedance(measurement, check)
    measurement.refresh_from_db()
    append_event(
        measurement=measurement,
        operation=Operation.CREATE,
        actor=actor,
        old_values=None,
        new_values=measurement_snapshot(measurement),
        changed_at=timezone.now(),
    )
    return measurement


@transaction.atomic
def update_measurement(*, actor, measurement: Measurement, expected_version: int,
                       place: MeasurementPlace, measured_at, temperature,
                       pressure, confirm_range: bool = False) -> Measurement:
    """Изменяет замер с проверкой версии и сохранением прежнего состояния."""
    locked = Measurement.objects.select_for_update().get(pk=measurement.pk)
    if expected_version != locked.version_no:
        raise StaleRecord(
            "Запись уже изменена другим пользователем. Обновите карточку и повторите ввод."
        )

    limit_version = limit_version_for(place, locked.limit_version if place.pk == locked.place_id else None)
    check = check_values(limit_version, temperature, pressure)
    if check.out_of_range and not confirm_range:
        raise RangeConfirmationRequired(limit_version, temperature, pressure)

    old_values = measurement_snapshot(locked)
    locked.place = place
    locked.limit_version = limit_version
    locked.measured_at = measured_at or locked.measured_at
    locked.temperature = temperature
    locked.pressure = pressure
    locked.range_confirmed = bool(check.out_of_range and confirm_range)
    locked.version_no = locked.version_no + 1
    locked.save()

    _sync_exceedance(locked, check)
    locked.refresh_from_db()
    append_event(
        measurement=locked,
        operation=Operation.UPDATE,
        actor=actor,
        old_values=old_values,
        new_values=measurement_snapshot(locked),
        changed_at=timezone.now(),
    )
    return locked


@transaction.atomic
def delete_measurement(*, actor, measurement: Measurement, expected_version: int) -> Measurement:
    """Логическое удаление записи с событием DELETE."""
    locked = Measurement.objects.select_for_update().get(pk=measurement.pk)
    if expected_version != locked.version_no:
        raise StaleRecord(
            "Запись уже изменена другим пользователем. Обновите карточку и повторите удаление."
        )
    old_values = measurement_snapshot(locked)
    locked.is_deleted = True
    locked.version_no = locked.version_no + 1
    locked.save(update_fields=["is_deleted", "version_no"])
    Exceedance.objects.filter(measurement=locked).delete()
    locked.refresh_from_db()
    append_event(
        measurement=locked,
        operation=Operation.DELETE,
        actor=actor,
        old_values=old_values,
        new_values=measurement_snapshot(locked),
        changed_at=timezone.now(),
    )
    return locked


def create_limit_version(*, place: MeasurementPlace, actor, t_min, t_max, p_min, p_max,
                         t_threshold, p_threshold) -> LimitVersion:
    """Создаёт новую версию норм для места замера."""
    last = place.limit_versions.order_by("-version_no").first()
    version_no = (last.version_no + 1) if last else 1
    version = LimitVersion(
        place=place,
        version_no=version_no,
        t_min=t_min,
        t_max=t_max,
        p_min=p_min,
        p_max=p_max,
        t_threshold=t_threshold,
        p_threshold=p_threshold,
        created_by=actor,
    )
    version.full_clean()
    version.save()
    return version


def places_without_limits():
    return MeasurementPlace.objects.filter(limit_versions__isnull=True)


def count_active_measurements() -> int:
    return Measurement.objects.filter(is_deleted=False).count()


def count_exceedances() -> int:
    return Exceedance.objects.filter(
        measurement__is_deleted=False
    ).filter(Q(t_exceeded=True) | Q(p_exceeded=True)).count()
