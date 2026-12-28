"""Модель данных АС «Журнал замеров».

Состав таблиц соответствует разделу 2.5 курсовой работы: users,
measurement_places, limit_versions, measurements, exceedance_records,
change_history, audit_state, integrity_checks.
"""
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone


class Role(models.TextChoices):
    OPERATOR = "OPERATOR", "Оператор"
    ADMIN = "ADMIN", "Администратор"


class User(AbstractUser):
    """Учётная запись с прикладной ролью (таблица users)."""

    role = models.CharField(
        "Роль", max_length=16, choices=Role.choices, default=Role.OPERATOR
    )

    class Meta:
        db_table = "users"
        verbose_name = "Пользователь"
        verbose_name_plural = "Пользователи"

    @property
    def is_operator(self) -> bool:
        return self.role == Role.OPERATOR

    @property
    def is_admin_role(self) -> bool:
        return self.role == Role.ADMIN or self.is_superuser

    @property
    def role_title(self) -> str:
        return Role(self.role).label

    def __str__(self) -> str:
        return f"{self.get_full_name() or self.username} ({self.role_title})"


class MeasurementPlace(models.Model):
    """Справочник мест замера (таблица measurement_places)."""

    name = models.CharField("Наименование места", max_length=150, unique=True)

    class Meta:
        db_table = "measurement_places"
        verbose_name = "Место замера"
        verbose_name_plural = "Места замеров"
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    def current_limit_version(self):
        """Действующая версия норм — версия с наибольшим номером."""
        return self.limit_versions.order_by("-version_no").first()


class LimitVersion(models.Model):
    """Версия допустимых диапазонов и порогов для места замера."""

    place = models.ForeignKey(
        MeasurementPlace, on_delete=models.PROTECT, related_name="limit_versions",
        verbose_name="Место замера",
    )
    version_no = models.PositiveIntegerField("Номер версии", default=1)
    t_min = models.DecimalField("Нижняя граница температуры", max_digits=12, decimal_places=3)
    t_max = models.DecimalField("Верхняя граница температуры", max_digits=12, decimal_places=3)
    p_min = models.DecimalField("Нижняя граница давления", max_digits=12, decimal_places=3)
    p_max = models.DecimalField("Верхняя граница давления", max_digits=12, decimal_places=3)
    t_threshold = models.DecimalField("Порог температуры", max_digits=12, decimal_places=3)
    p_threshold = models.DecimalField("Порог давления", max_digits=12, decimal_places=3)
    created_at = models.DateTimeField("Создана", default=timezone.now)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="limit_versions", verbose_name="Автор версии",
    )

    class Meta:
        db_table = "limit_versions"
        verbose_name = "Версия норм"
        verbose_name_plural = "Версии норм"
        ordering = ["place__name", "-version_no"]
        constraints = [
            models.UniqueConstraint(fields=["place", "version_no"], name="uq_limit_place_version"),
            # пара (id, place_id) уникальна — на неё ссылается запись журнала
            models.UniqueConstraint(fields=["id", "place"], name="uq_limit_id_place"),
            models.CheckConstraint(condition=Q(t_min__lt=models.F("t_max")),
                                   name="ck_limit_t_range"),
            models.CheckConstraint(condition=Q(p_min__lt=models.F("p_max")),
                                   name="ck_limit_p_range"),
            models.CheckConstraint(
                condition=Q(t_threshold__gte=models.F("t_min"))
                & Q(t_threshold__lte=models.F("t_max")),
                name="ck_limit_t_threshold_inside",
            ),
            models.CheckConstraint(
                condition=Q(p_threshold__gte=models.F("p_min"))
                & Q(p_threshold__lte=models.F("p_max")),
                name="ck_limit_p_threshold_inside",
            ),
        ]

    def clean(self):
        if self.t_min is not None and self.t_max is not None and self.t_min >= self.t_max:
            raise ValidationError({"t_min": "Нижняя граница температуры должна быть меньше верхней."})
        if self.p_min is not None and self.p_max is not None and self.p_min >= self.p_max:
            raise ValidationError({"p_min": "Нижняя граница давления должна быть меньше верхней."})
        if self.t_threshold is not None and not (self.t_min <= self.t_threshold <= self.t_max):
            raise ValidationError({"t_threshold": "Порог температуры должен находиться внутри диапазона."})
        if self.p_threshold is not None and not (self.p_min <= self.p_threshold <= self.p_max):
            raise ValidationError({"p_threshold": "Порог давления должен находиться внутри диапазона."})

    def save(self, *args, **kwargs):
        if self.pk:
            original = LimitVersion.objects.filter(pk=self.pk).first()
            if original and self._used_by_measurements():
                raise ValidationError("Использованная версия норм не может быть изменена.")
        super().save(*args, **kwargs)

    def _used_by_measurements(self) -> bool:
        return self.measurements.exists()

    def temperature_in_range(self, value: Decimal) -> bool:
        return self.t_min <= value <= self.t_max

    def pressure_in_range(self, value: Decimal) -> bool:
        return self.p_min <= value <= self.p_max

    def temperature_exceeded(self, value: Decimal) -> bool:
        return value > self.t_threshold

    def pressure_exceeded(self, value: Decimal) -> bool:
        return value > self.p_threshold

    def __str__(self) -> str:
        return f"{self.place.name}, версия {self.version_no}"


class Measurement(models.Model):
    """Запись журнала (таблица measurements)."""

    place = models.ForeignKey(
        MeasurementPlace, on_delete=models.PROTECT, related_name="measurements",
        verbose_name="Место замера",
    )
    limit_version = models.ForeignKey(
        LimitVersion, on_delete=models.PROTECT, related_name="measurements",
        verbose_name="Версия норм",
    )
    measured_at = models.DateTimeField("Дата и время замера", default=timezone.now)
    temperature = models.DecimalField("Температура, °C", max_digits=12, decimal_places=3)
    pressure = models.DecimalField("Давление, кПа", max_digits=12, decimal_places=3)
    range_confirmed = models.BooleanField("Выход за диапазон подтверждён", default=False)
    version_no = models.PositiveIntegerField("Версия записи", default=1)
    is_deleted = models.BooleanField("Логически удалена", default=False)

    class Meta:
        db_table = "measurements"
        verbose_name = "Замер"
        verbose_name_plural = "Замеры"
        ordering = ["-measured_at", "-id"]
        constraints = [
            models.CheckConstraint(condition=Q(version_no__gt=0), name="ck_measurement_version"),
        ]

    @property
    def temperature_exceeded(self) -> bool:
        exceedance = getattr(self, "exceedance", None)
        return bool(exceedance and exceedance.t_exceeded)

    @property
    def pressure_exceeded(self) -> bool:
        exceedance = getattr(self, "exceedance", None)
        return bool(exceedance and exceedance.p_exceeded)

    @property
    def has_exceedance(self) -> bool:
        return self.temperature_exceeded or self.pressure_exceeded

    @property
    def status_title(self) -> str:
        if self.is_deleted:
            return "Удалён"
        if self.has_exceedance:
            return "Превышение"
        return "Норма"

    def __str__(self) -> str:
        return f"Замер № {self.pk} от {self.measured_at:%d.%m.%Y %H:%M}"


class Exceedance(models.Model):
    """Регистрация превышения по записи журнала (таблица exceedance_records)."""

    measurement = models.OneToOneField(
        Measurement, on_delete=models.CASCADE, primary_key=True,
        related_name="exceedance", verbose_name="Замер",
    )
    t_exceeded = models.BooleanField("Превышение температуры", default=False)
    p_exceeded = models.BooleanField("Превышение давления", default=False)
    detected_at = models.DateTimeField("Зарегистрировано", default=timezone.now)

    class Meta:
        db_table = "exceedance_records"
        verbose_name = "Превышение"
        verbose_name_plural = "Превышения"
        constraints = [
            models.CheckConstraint(
                condition=Q(t_exceeded=True) | Q(p_exceeded=True),
                name="ck_exceedance_any",
            ),
        ]

    def __str__(self) -> str:
        signs = []
        if self.t_exceeded:
            signs.append("температура")
        if self.p_exceeded:
            signs.append("давление")
        return f"Замер № {self.measurement_id}: {' и '.join(signs)}"


class Operation(models.TextChoices):
    CREATE = "CREATE", "Добавление"
    UPDATE = "UPDATE", "Изменение"
    DELETE = "DELETE", "Удаление"


class ChangeHistory(models.Model):
    """Неизменяемое событие истории (таблица change_history)."""

    measurement = models.ForeignKey(
        Measurement, on_delete=models.PROTECT, related_name="history",
        verbose_name="Замер",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="changes", verbose_name="Автор изменения",
    )
    actor_name_snapshot = models.CharField("Имя автора в момент события", max_length=150)
    changed_at = models.DateTimeField("Дата и время действия", default=timezone.now)
    operation = models.CharField("Тип операции", max_length=6, choices=Operation.choices)
    record_version = models.PositiveIntegerField("Версия записи")
    old_values = models.JSONField("Прежнее состояние", null=True, blank=True)
    new_values = models.JSONField("Новое состояние")
    previous_hash = models.CharField("Хеш предыдущего события", max_length=64)
    entry_hash = models.CharField("Хеш события", max_length=64, unique=True)

    class Meta:
        db_table = "change_history"
        verbose_name = "Событие истории"
        verbose_name_plural = "История изменений"
        ordering = ["id"]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValidationError("Записи истории изменений защищены от изменения.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Записи истории изменений защищены от удаления.")

    def __str__(self) -> str:
        return f"{self.get_operation_display()} • замер № {self.measurement_id}"


class AuditState(models.Model):
    """Вершина цепочки истории (таблица audit_state)."""

    id = models.SmallIntegerField(primary_key=True, default=1)
    last_event = models.ForeignKey(
        ChangeHistory, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="+", verbose_name="Последнее событие",
    )
    event_count = models.BigIntegerField("Количество событий", default=0)
    head_hash = models.CharField("Хеш вершины", max_length=64)

    class Meta:
        db_table = "audit_state"
        verbose_name = "Состояние цепочки истории"
        verbose_name_plural = "Состояние цепочки истории"
        constraints = [
            models.CheckConstraint(condition=Q(event_count__gte=0), name="ck_audit_count"),
        ]

    def __str__(self) -> str:
        return f"Событий: {self.event_count}"


class IntegrityCheck(models.Model):
    """Результат периодической проверки целостности (таблица integrity_checks)."""

    checked_at = models.DateTimeField("Дата и время проверки", default=timezone.now)
    checked_event_count = models.BigIntegerField("Просмотрено событий")
    checked_head_id = models.BigIntegerField("Проверенная вершина", null=True, blank=True)
    computed_head_hash = models.CharField("Вычисленный хеш", max_length=64)
    is_valid = models.BooleanField("История целостна", default=True)
    diagnostic = models.TextField("Диагностика", blank=True, default="")

    class Meta:
        db_table = "integrity_checks"
        verbose_name = "Результат проверки целостности"
        verbose_name_plural = "Результаты проверок целостности"
        ordering = ["-checked_at", "-id"]

    def __str__(self) -> str:
        return f"Проверка {self.checked_at:%d.%m.%Y %H:%M}: {'успешно' if self.is_valid else 'нарушение'}"
