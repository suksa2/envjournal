"""История изменений: неизменяемые события и цепочка хешей.

Каждое событие содержит канонический JSON-снимок состояния записи и хеш,
вычисленный от хеша предыдущего события. Цепочка позволяет обнаружить
изменение или удаление события в обход приложения.
"""
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone as dt_timezone

from django.db import transaction
from django.utils import timezone

from .models import AuditState, ChangeHistory, IntegrityCheck, Measurement, Operation

GENESIS_HASH = "0" * 64


def _json_default(value):
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def canonical_json(payload) -> str:
    """Каноническое представление снимка: сортировка ключей, без пробелов."""
    return json.dumps(
        payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
        default=_json_default,
    )


def hash_time(value: datetime) -> str:
    """Единое представление времени события для вычисления хеша.

    Значение приводится к UTC: при чтении из базы время возвращается в UTC,
    поэтому хеш не должен зависеть от часового пояса вызывающей стороны.
    """
    return value.astimezone(dt_timezone.utc).isoformat()


def compute_hash(previous_hash: str, payload) -> str:
    material = f"{previous_hash}|{canonical_json(payload)}".encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def measurement_snapshot(measurement: Measurement) -> dict:
    """Снимок состояния записи для истории."""
    exceedance = getattr(measurement, "exceedance", None)
    return {
        "id": measurement.pk,
        "place_id": measurement.place_id,
        "place_name": measurement.place.name,
        "limit_version_id": measurement.limit_version_id,
        "limit_version_no": measurement.limit_version.version_no,
        "measured_at": measurement.measured_at.isoformat(),
        "temperature": str(measurement.temperature),
        "pressure": str(measurement.pressure),
        "range_confirmed": measurement.range_confirmed,
        "version_no": measurement.version_no,
        "is_deleted": measurement.is_deleted,
        "t_exceeded": bool(exceedance and exceedance.t_exceeded),
        "p_exceeded": bool(exceedance and exceedance.p_exceeded),
    }


def get_state(lock: bool = False) -> AuditState:
    queryset = AuditState.objects.all()
    if lock:
        queryset = queryset.select_for_update()
    state = queryset.filter(pk=1).first()
    if state is None:
        state = AuditState.objects.create(pk=1, last_event=None, event_count=0,
                                          head_hash=GENESIS_HASH)
    return state


def append_event(*, measurement: Measurement, operation: str, actor,
                 old_values: dict | None, new_values: dict,
                 changed_at=None) -> ChangeHistory:
    """Добавляет событие истории и обновляет вершину цепочки."""
    changed_at = changed_at or timezone.now()
    actor_name = actor.get_full_name() if actor and actor.get_full_name() else (
        actor.username if actor else "система"
    )
    with transaction.atomic():
        state = get_state(lock=True)
        previous_hash = state.head_hash or GENESIS_HASH
        payload = {
            "measurement_id": measurement.pk,
            "operation": operation,
            "record_version": measurement.version_no,
            "changed_at": hash_time(changed_at),
            "actor_id": getattr(actor, "pk", None),
            "actor_name": actor_name,
            "old_values": old_values,
            "new_values": new_values,
        }
        entry_hash = compute_hash(previous_hash, payload)
        event = ChangeHistory.objects.create(
            measurement=measurement,
            actor=actor,
            actor_name_snapshot=actor_name,
            changed_at=changed_at,
            operation=operation,
            record_version=measurement.version_no,
            old_values=old_values,
            new_values=new_values,
            previous_hash=previous_hash,
            entry_hash=entry_hash,
        )
        state.last_event = event
        state.event_count = state.event_count + 1
        state.head_hash = entry_hash
        state.save(update_fields=["last_event", "event_count", "head_hash"])
    return event


@dataclass
class VerificationResult:
    is_valid: bool
    event_count: int
    head_hash: str
    head_id: int | None
    diagnostic: str

    @property
    def status_title(self) -> str:
        return "История целостна" if self.is_valid else "Обнаружено нарушение"


def verify_chain() -> VerificationResult:
    """Проверяет цепочку хешей и соответствие вершины контрольной строке."""
    with transaction.atomic():
        state = get_state(lock=True)
        previous = GENESIS_HASH
        count = 0
        head_id = None
        problem = ""
        for event in ChangeHistory.objects.order_by("id").iterator():
            payload = {
                "measurement_id": event.measurement_id,
                "operation": event.operation,
                "record_version": event.record_version,
                "changed_at": hash_time(event.changed_at),
                "actor_id": event.actor_id,
                "actor_name": event.actor_name_snapshot,
                "old_values": event.old_values,
                "new_values": event.new_values,
            }
            expected = compute_hash(previous, payload)
            if event.previous_hash != previous:
                problem = (f"Событие {event.pk}: разорвана связь с предыдущим "
                           f"событием (ожидался хеш {previous[:12]}…).")
                break
            if event.entry_hash != expected:
                problem = (f"Событие {event.pk}: хеш не соответствует содержимому "
                           f"(ожидался {expected[:12]}…).")
                break
            previous = expected
            count += 1
            head_id = event.pk

        if not problem:
            if count != state.event_count:
                problem = (f"Количество событий не совпадает с контрольным: "
                           f"{count} вместо {state.event_count}.")
            elif previous != state.head_hash:
                problem = "Хеш вершины не совпадает с контрольным значением."

        result = VerificationResult(
            is_valid=not problem,
            event_count=count,
            head_hash=previous,
            head_id=head_id,
            diagnostic=problem or "Все события цепочки согласованы.",
        )
        IntegrityCheck.objects.create(
            checked_at=timezone.now(),
            checked_event_count=count,
            checked_head_id=head_id,
            computed_head_hash=previous,
            is_valid=result.is_valid,
            diagnostic=result.diagnostic,
        )
    return result


def history_queryset():
    return ChangeHistory.objects.select_related("measurement", "actor", "measurement__place")


__all__ = [
    "GENESIS_HASH", "Operation", "append_event", "canonical_json", "compute_hash",
    "history_queryset", "measurement_snapshot", "verify_chain", "VerificationResult",
]

FIELD_TITLES = {
    "temperature": "Температура, °C",
    "pressure": "Давление, кПа",
    "measured_at": "Дата и время замера",
    "place_name": "Место замера",
    "limit_version_no": "Версия норм",
    "range_confirmed": "Подтверждение диапазона",
    "is_deleted": "Признак удаления",
    "t_exceeded": "Превышение температуры",
    "p_exceeded": "Превышение давления",
}


def _show(key, value):
    if isinstance(value, bool):
        return "да" if value else "нет"
    if key == "measured_at" and value:
        from datetime import datetime, timezone as dt_timezone

        try:
            moment = datetime.fromisoformat(str(value))
            return moment.strftime("%d.%m.%Y %H:%M")
        except ValueError:
            return str(value)
    return str(value)


def describe_changes(event) -> list:
    """Список изменений «поле — было — стало» для события истории."""
    old = event.old_values or {}
    new = event.new_values or {}
    rows = []
    for key, title in FIELD_TITLES.items():
        if key not in new:
            continue
        old_value = old.get(key)
        new_value = new.get(key)
        if old_value == new_value:
            continue
        rows.append({
            "title": title,
            "old": _show(key, old_value) if old else "—",
            "new": _show(key, new_value),
        })
    return rows
