"""Регистрация моделей в административной части Django.

Справочники мест замера и версии норм доступны администратору также через
экран «Справочники» приложения; здесь они доступны для полного сопровождения.
"""
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import (AuditState, ChangeHistory, Exceedance, IntegrityCheck,
                     LimitVersion, Measurement, MeasurementPlace, User)


@admin.register(User)
class JournalUserAdmin(UserAdmin):
    list_display = ("username", "get_full_name", "role", "is_active")
    list_filter = ("role", "is_active")
    fieldsets = UserAdmin.fieldsets + (("Прикладные данные", {"fields": ("role",)}),)


@admin.register(MeasurementPlace)
class PlaceAdmin(admin.ModelAdmin):
    list_display = ("name",)
    search_fields = ("name",)


@admin.register(LimitVersion)
class LimitVersionAdmin(admin.ModelAdmin):
    list_display = ("place", "version_no", "t_min", "t_max", "t_threshold",
                    "p_min", "p_max", "p_threshold", "created_at")
    list_filter = ("place",)
    readonly_fields = ("created_at",)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Measurement)
class MeasurementAdmin(admin.ModelAdmin):
    list_display = ("id", "place", "measured_at", "temperature", "pressure",
                    "range_confirmed", "version_no", "is_deleted")
    list_filter = ("place", "is_deleted")
    search_fields = ("id",)
    date_hierarchy = "measured_at"
    readonly_fields = ("version_no",)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Exceedance)
class ExceedanceAdmin(admin.ModelAdmin):
    list_display = ("measurement", "t_exceeded", "p_exceeded", "detected_at")


@admin.register(ChangeHistory)
class ChangeHistoryAdmin(admin.ModelAdmin):
    list_display = ("id", "measurement", "operation", "actor_name_snapshot",
                    "record_version", "changed_at")
    list_filter = ("operation",)
    search_fields = ("actor_name_snapshot",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(AuditState)
class AuditStateAdmin(admin.ModelAdmin):
    list_display = ("id", "event_count", "last_event", "head_hash")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(IntegrityCheck)
class IntegrityCheckAdmin(admin.ModelAdmin):
    list_display = ("checked_at", "checked_event_count", "is_valid", "diagnostic")
    list_filter = ("is_valid",)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
