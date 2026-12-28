"""Демонстрационный набор данных для учебного стенда.

Создаёт шесть мест замера, две версии норм по каждому месту, пользователей
admin и operator, а также записи журнала за три месяца (12 замеров в сутки)
с историей изменений и контрольной проверкой целостности.
"""
import random
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from journal.audit import append_event, measurement_snapshot, verify_chain
from journal.models import (AuditState, ChangeHistory, Exceedance, IntegrityCheck,
                            LimitVersion, Measurement, MeasurementPlace, Operation,
                            Role, User)
from journal.services import check_values

PLACES = [
    # (название, старые нормы, новые нормы)
    ("Печь № 1 участка термообработки",
     dict(t_min=-20, t_max=60, p_min=80, p_max=120, t_threshold=30, p_threshold=105),
     dict(t_min=-20, t_max=60, p_min=80, p_max=120, t_threshold=32, p_threshold=106)),
    ("Печь № 2 участка термообработки",
     dict(t_min=-20, t_max=60, p_min=80, p_max=120, t_threshold=30, p_threshold=105),
     dict(t_min=-20, t_max=60, p_min=80, p_max=120, t_threshold=31, p_threshold=105)),
    ("Печь № 3 участка термообработки",
     dict(t_min=-20, t_max=60, p_min=80, p_max=120, t_threshold=30, p_threshold=105),
     dict(t_min=-20, t_max=60, p_min=80, p_max=120, t_threshold=30, p_threshold=104)),
    ("Компрессорный участок: ресивер",
     dict(t_min=10, t_max=45, p_min=600, p_max=800, t_threshold=38, p_threshold=770),
     dict(t_min=10, t_max=45, p_min=600, p_max=800, t_threshold=40, p_threshold=775)),
    ("Компрессорный участок: воздух после охлаждения",
     dict(t_min=5, t_max=30, p_min=100, p_max=140, t_threshold=27, p_threshold=132),
     dict(t_min=5, t_max=30, p_min=100, p_max=140, t_threshold=28, p_threshold=133)),
    ("Лаборатория контроля технологической среды",
     dict(t_min=18, t_max=26, p_min=95, p_max=105, t_threshold=25, p_threshold=104),
     dict(t_min=18, t_max=26, p_min=95, p_max=105, t_threshold=25, p_threshold=104)),
]

BASE_VALUES = {
    "Печь № 1 участка термообработки": (24.5, 101.5),
    "Печь № 2 участка термообработки": (25.5, 100.5),
    "Печь № 3 участка термообработки": (26.0, 99.0),
    "Компрессорный участок: ресивер": (32.0, 690.0),
    "Компрессорный участок: воздух после охлаждения": (21.0, 118.0),
    "Лаборатория контроля технологической среды": (22.5, 100.0),
}


class Command(BaseCommand):
    help = "Создаёт демонстрационные данные: места замера, нормы, пользователей и замеры."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=90,
                            help="Глубина истории в календарных днях (по умолчанию 90).")
        parser.add_argument("--reset", action="store_true",
                            help="Удалить существующие записи перед созданием новых.")
        parser.add_argument("--if-empty", action="store_true",
                            help="Ничего не делать, если демонстрационные места уже есть.")

    def handle(self, *args, **options):
        days = max(7, options["days"])
        rnd = random.Random(2026)

        if options["if_empty"] and MeasurementPlace.objects.exists():
            self.stdout.write("Демонстрационные данные уже есть — пропускаем наполнение.")
            return

        if options["reset"]:
            self._reset()

        admin = self._ensure_user("admin", "admin12345", Role.ADMIN,
                                  "Администратор", "Системы", is_superuser=True)
        operator = self._ensure_user("operator", "operator12345", Role.OPERATOR,
                                     "Пётр", "Смирнов")

        today = timezone.localdate()
        start_day = today - timedelta(days=days - 1)
        version_switch = start_day + timedelta(days=int(days * 0.6))

        places = {}
        for name, old_norms, new_norms in PLACES:
            place, _ = MeasurementPlace.objects.get_or_create(name=name)
            places[name] = place
            versions = place.limit_versions.order_by("version_no")
            if not versions:
                LimitVersion.objects.create(
                    place=place, version_no=1, created_by=admin,
                    created_at=timezone.make_aware(datetime.combine(
                        start_day - timedelta(days=60), time(9, 0))),
                    **{key: Decimal(str(value)) for key, value in old_norms.items()},
                )
                LimitVersion.objects.create(
                    place=place, version_no=2, created_by=admin,
                    created_at=timezone.make_aware(datetime.combine(version_switch, time(9, 0))),
                    **{key: Decimal(str(value)) for key, value in new_norms.items()},
                )

        created = 0
        exceedances = 0
        confirmed = 0
        tz = timezone.get_current_timezone()
        day = start_day
        while day <= today:
            if day.weekday() >= 5:
                day += timedelta(days=1)
                continue
            for name, place in places.items():
                versions = list(place.limit_versions.order_by("version_no"))
                limit = versions[-1] if day >= version_switch else versions[0]
                base_t, base_p = BASE_VALUES[name]
                for hour, actor in ((7, operator), (19, operator)):
                    measured_at = timezone.make_aware(
                        datetime.combine(day, time(hour, rnd.randint(0, 25))), tz
                    )
                    if Measurement.objects.filter(
                        place=place, measured_at=measured_at
                    ).exists():
                        continue
                    temperature = Decimal(str(round(base_t + rnd.uniform(-3.5, 3.5), 1)))
                    pressure = Decimal(str(round(base_p + rnd.uniform(-4.0, 4.0), 1)))

                    if rnd.random() < 0.09:      # имитация отклонения режима
                        temperature = Decimal(str(round(
                            float(limit.t_threshold) + rnd.uniform(0.5, 6.0), 1)))
                        if rnd.random() < 0.4:
                            pressure = Decimal(str(round(
                                float(limit.p_threshold) + rnd.uniform(0.5, 4.0), 1)))
                    measurement = Measurement.objects.create(
                        place=place, limit_version=limit, measured_at=measured_at,
                        temperature=temperature, pressure=pressure, version_no=1,
                        range_confirmed=False,
                    )
                    check = check_values(limit, temperature, pressure)
                    if check.out_of_range:
                        # по правилам системы запись вне диапазона сохраняется
                        # только после явного подтверждения
                        measurement.range_confirmed = True
                        measurement.save(update_fields=["range_confirmed"])
                        confirmed += 1
                    if check.has_exceedance:
                        Exceedance.objects.create(
                            measurement=measurement,
                            t_exceeded=check.t_exceeded,
                            p_exceeded=check.p_exceeded,
                            detected_at=measured_at + timedelta(minutes=5),
                        )
                        exceedances += 1
                    append_event(
                        measurement=measurement, operation=Operation.CREATE,
                        actor=actor, old_values=None,
                        new_values=measurement_snapshot(measurement),
                        changed_at=measured_at + timedelta(minutes=2),
                    )
                    created += 1

                    # редкие исправления: демонстрация событий UPDATE
                    if rnd.random() < 0.03:
                        old_values = measurement_snapshot(measurement)
                        measurement.temperature = Decimal(str(round(
                            float(temperature) - 0.5, 1)))
                        measurement.pressure = Decimal(str(round(float(pressure) + 0.3, 1)))
                        measurement.range_confirmed = False
                        measurement.version_no += 1
                        measurement.save()
                        check2 = check_values(limit, measurement.temperature,
                                              measurement.pressure)
                        if check2.has_exceedance:
                            Exceedance.objects.update_or_create(
                                measurement=measurement,
                                defaults=dict(t_exceeded=check2.t_exceeded,
                                              p_exceeded=check2.p_exceeded,
                                              detected_at=measured_at + timedelta(minutes=30)),
                            )
                        else:
                            Exceedance.objects.filter(measurement=measurement).delete()
                        append_event(
                            measurement=measurement, operation=Operation.UPDATE,
                            actor=admin, old_values=old_values,
                            new_values=measurement_snapshot(measurement),
                            changed_at=measured_at + timedelta(hours=2),
                        )
            day += timedelta(days=1)

        result = verify_chain()
        self.stdout.write(self.style.SUCCESS(
            f"Создано записей: {created}, превышений: {exceedances}, "
            f"подтверждений диапазона: {confirmed}, мест замера: {len(places)}."
        ))
        self.stdout.write(
            f"История изменений: {result.event_count} событий, "
            f"проверка {'пройдена' if result.is_valid else 'выявила нарушение'}."
        )
        self.stdout.write("Учётные записи: admin / admin12345, operator / operator12345")

    def _ensure_user(self, username, password, role, first_name, last_name,
                     is_superuser=False):
        user = User.objects.filter(username=username).first()
        if user is None:
            user = User.objects.create_user(
                username=username, password=password, role=role,
                first_name=first_name, last_name=last_name,
                is_staff=is_superuser, is_superuser=is_superuser,
            )
        else:
            user.role = role
            user.is_staff = user.is_staff or is_superuser
            user.save()
        return user

    def _reset(self):
        with transaction.atomic():
            Exceedance.objects.all().delete()
            ChangeHistory.objects.all().delete()
            IntegrityCheck.objects.all().delete()
            AuditState.objects.all().delete()
            Measurement.objects.all().delete()
            LimitVersion.objects.all().delete()
            MeasurementPlace.objects.all().delete()
        self.stdout.write("Существующие данные удалены.")
