"""Управление доступом: проверка роли пользователя.

Роли из раздела 1.7 курсовой работы:
  OPERATOR — регистрация замеров, поиск, графики и отчёты;
  ADMIN    — дополнительно история изменений, результаты проверок,
             справочник мест замера и версии норм.
"""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

from .models import Role


def role_required(*roles):
    """Разрешает вызов только пользователям с одной из указанных ролей."""

    def decorator(view):
        @login_required
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            user = request.user
            allowed = user.role in roles or user.is_superuser
            if not allowed:
                raise PermissionDenied("Недостаточно прав для выполнения операции.")
            return view(request, *args, **kwargs)

        return wrapper

    return decorator


def admin_required(view):
    return role_required(Role.ADMIN)(view)


def operator_required(view):
    return role_required(Role.OPERATOR, Role.ADMIN)(view)
