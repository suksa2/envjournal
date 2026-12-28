"""Формы приложения: замер, фильтры журнала, графики и отчёты, справочники."""
from datetime import date, datetime, time

from django import forms
from django.utils import timezone

from .models import LimitVersion, MeasurementPlace


def _localize(value: datetime) -> datetime:
    if timezone.is_naive(value):
        return timezone.make_aware(value, timezone.get_current_timezone())
    return value


class MeasurementForm(forms.Form):
    """Форма регистрации и изменения замера."""

    place = forms.ModelChoiceField(
        queryset=MeasurementPlace.objects.all(),
        label="Место замера",
        empty_label="— выберите место —",
    )
    measured_at = forms.DateTimeField(
        label="Дата и время замера",
        input_formats=["%Y-%m-%dT%H:%M", "%d.%m.%Y %H:%M"],
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
        help_text="Заполняется автоматически; при необходимости уточните вручную.",
    )
    temperature = forms.DecimalField(
        label="Температура, °C", max_digits=12, decimal_places=3,
        widget=forms.NumberInput(attrs={"step": "0.001", "placeholder": "например 24.5"}),
    )
    pressure = forms.DecimalField(
        label="Давление, кПа", max_digits=12, decimal_places=3,
        widget=forms.NumberInput(attrs={"step": "0.001", "placeholder": "например 101.3"}),
    )
    record_version = forms.IntegerField(required=False, widget=forms.HiddenInput())

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound and not self.initial.get("measured_at"):
            self.initial["measured_at"] = timezone.localtime().replace(second=0, microsecond=0)

    def clean_measured_at(self):
        return _localize(self.cleaned_data["measured_at"])


class JournalFilterForm(forms.Form):
    """Фильтры журнала: место, период, значения и диапазоны."""

    place = forms.ModelChoiceField(
        queryset=MeasurementPlace.objects.all(), required=False,
        label="Место замера", empty_label="Все места",
    )
    date_from = forms.DateField(
        required=False, label="Дата с",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    date_to = forms.DateField(
        required=False, label="Дата по",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    temperature = forms.DecimalField(
        required=False, label="Температура =", max_digits=12, decimal_places=3,
        widget=forms.NumberInput(attrs={"step": "0.001"}),
    )
    pressure = forms.DecimalField(
        required=False, label="Давление =", max_digits=12, decimal_places=3,
        widget=forms.NumberInput(attrs={"step": "0.001"}),
    )
    t_min = forms.DecimalField(required=False, label="Т от", max_digits=12, decimal_places=3,
                               widget=forms.NumberInput(attrs={"step": "0.001"}))
    t_max = forms.DecimalField(required=False, label="Т до", max_digits=12, decimal_places=3,
                               widget=forms.NumberInput(attrs={"step": "0.001"}))
    p_min = forms.DecimalField(required=False, label="P от", max_digits=12, decimal_places=3,
                               widget=forms.NumberInput(attrs={"step": "0.001"}))
    p_max = forms.DecimalField(required=False, label="P до", max_digits=12, decimal_places=3,
                               widget=forms.NumberInput(attrs={"step": "0.001"}))
    status = forms.ChoiceField(
        required=False, label="Статус",
        choices=[("all", "Все записи"), ("normal", "В пределах нормы"),
                 ("exceeded", "С превышением")],
    )
    include_deleted = forms.BooleanField(required=False, label="Показать удалённые")


class ReportForm(forms.Form):
    """Параметры графика и отчёта."""

    place = forms.ModelChoiceField(
        queryset=MeasurementPlace.objects.all(), required=False,
        label="Место замера", empty_label="Все места",
    )
    parameter = forms.ChoiceField(
        label="Параметр",
        choices=[("temperature", "Температура"), ("pressure", "Давление")],
        initial="temperature",
        required=False,
    )
    preset = forms.ChoiceField(
        label="Период",
        choices=[("day", "Сутки"), ("week", "Неделя"), ("month", "Месяц"),
                 ("custom", "Произвольный интервал")],
        initial="week",
        widget=forms.RadioSelect(attrs={"class": "preset-radio"}),
    )
    date_from = forms.DateField(
        required=False, label="Начало периода",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    date_to = forms.DateField(
        required=False, label="Окончание периода",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )

    def clean(self):
        cleaned = super().clean()
        preset = cleaned.get("preset") or "week"
        date_from = cleaned.get("date_from")
        date_to = cleaned.get("date_to")
        if preset == "custom":
            if not date_from or not date_to:
                raise forms.ValidationError("Для произвольного интервала укажите обе даты.")
            if date_from > date_to:
                raise forms.ValidationError("Начало периода не может быть позже окончания.")
        else:
            from .analytics import period_for_preset
            date_from, date_to = period_for_preset(preset)
        cleaned["date_from"] = date_from
        cleaned["date_to"] = date_to
        cleaned["parameter"] = cleaned.get("parameter") or "temperature"
        return cleaned


class PlaceForm(forms.ModelForm):
    class Meta:
        model = MeasurementPlace
        fields = ["name"]
        labels = {"name": "Наименование места замера"}


class LimitVersionForm(forms.ModelForm):
    """Новая версия норм для места замера."""

    class Meta:
        model = LimitVersion
        fields = ["place", "t_min", "t_max", "p_min", "p_max", "t_threshold", "p_threshold"]
        labels = {
            "place": "Место замера",
            "t_min": "Температура: нижняя граница, °C",
            "t_max": "Температура: верхняя граница, °C",
            "p_min": "Давление: нижняя граница, кПа",
            "p_max": "Давление: верхняя граница, кПа",
            "t_threshold": "Порог температуры, °C",
            "p_threshold": "Порог давления, кПа",
        }
        widgets = {
            name: forms.NumberInput(attrs={"step": "0.001"})
            for name in ("t_min", "t_max", "p_min", "p_max", "t_threshold", "p_threshold")
        }

    def __init__(self, *args, **kwargs):
        place = kwargs.pop("place", None)
        super().__init__(*args, **kwargs)
        if place is not None:
            self.fields["place"].queryset = MeasurementPlace.objects.filter(pk=place.pk)
            self.fields["place"].initial = place.pk
        self.fields["place"].empty_label = "— выберите место —"
