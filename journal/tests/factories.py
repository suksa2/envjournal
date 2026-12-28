"""Вспомогательные фабрики для тестов."""
from decimal import Decimal

from journal.models import LimitVersion, MeasurementPlace, Role, User


def make_user(username="operator", password="operator12345", role=Role.OPERATOR, **extra):
    return User.objects.create_user(username=username, password=password, role=role, **extra)


def make_place(name="Тестовое место", version_no=1, t_min=-20, t_max=60, p_min=80, p_max=120,
               t_threshold=30, p_threshold=105):
    place = MeasurementPlace.objects.create(name=name)
    LimitVersion.objects.create(
        place=place,
        version_no=version_no,
        t_min=Decimal(str(t_min)),
        t_max=Decimal(str(t_max)),
        p_min=Decimal(str(p_min)),
        p_max=Decimal(str(p_max)),
        t_threshold=Decimal(str(t_threshold)),
        p_threshold=Decimal(str(p_threshold)),
    )
    return place
