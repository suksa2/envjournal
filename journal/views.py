"""Представления АС «Журнал замеров»."""
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import analytics, services
from .access import admin_required, operator_required
from .audit import describe_changes, history_queryset, verify_chain
from .forms import (JournalFilterForm, LimitVersionForm, MeasurementForm, PlaceForm,
                    ReportForm)
from .models import (ChangeHistory, IntegrityCheck, LimitVersion, Measurement,
                     MeasurementPlace, Operation)
from .repository import JournalFilter, journal_queryset, journal_summary

PAGE_SIZE = 15


class AppLoginView(LoginView):
    template_name = "registration/login.html"
    redirect_authenticated_user = True

    def form_invalid(self, form):
        messages.error(self.request, "Неверное имя пользователя или пароль.")
        return super().form_invalid(form)


class AppLogoutView(LogoutView):
    next_page = "login"


def _limits_table():
    """Действующие нормы по всем местам для подсказки на форме замера."""
    rows = []
    for place in MeasurementPlace.objects.all():
        version = place.current_limit_version()
        if version:
            rows.append({"place": place, "version": version})
    return rows


def _dashboard_context():
    today = timezone.localdate()
    month = analytics.collect(analytics.ReportParams(
        place_id=None, parameter="temperature",
        date_from=today - timedelta(days=29), date_to=today,
    ))
    return {
        "month_measurements": len(month.measurements),
        "last_check": IntegrityCheck.objects.first(),
        "places": MeasurementPlace.objects.count(),
        "series": analytics.dashboard_series(14),
    }


@login_required
def journal_list(request):
    """Журнал замеров: список записей с фильтрами (подсистема хранения и поиска)."""
    form = JournalFilterForm(request.GET or None)
    flt = JournalFilter()
    if form.is_valid():
        data = form.cleaned_data
        flt = JournalFilter(
            place_id=data["place"].pk if data.get("place") else None,
            date_from=data.get("date_from"),
            date_to=data.get("date_to"),
            temperature=data.get("temperature"),
            pressure=data.get("pressure"),
            t_min=data.get("t_min"),
            t_max=data.get("t_max"),
            p_min=data.get("p_min"),
            p_max=data.get("p_max"),
            status=data.get("status") or "all",
            include_deleted=bool(data.get("include_deleted")) and request.user.is_admin_role,
        )
    queryset = journal_queryset(flt)
    summary = journal_summary(queryset)
    paginator = Paginator(queryset, PAGE_SIZE)
    page = paginator.get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    context = {
        "form": form,
        "page_obj": page,
        "summary": summary,
        "has_filters": not flt.is_empty(),
        "query": params.urlencode(),
        "dashboard": _dashboard_context(),
    }
    return render(request, "journal/list.html", context)


@login_required
def measurement_detail(request, pk: int):
    """Карточка записи журнала."""
    measurement = get_object_or_404(
        Measurement.objects.select_related("place", "limit_version", "exceedance"), pk=pk
    )
    events = measurement.history.select_related("actor").order_by("-id")
    check = services.check_values(
        measurement.limit_version, measurement.temperature, measurement.pressure
    )
    context = {
        "measurement": measurement,
        "events": events if request.user.is_admin_role else events.none(),
        "can_view_history": request.user.is_admin_role,
        "comparison": {
            "temperature": {"in_range": check.t_in_range, "exceeded": check.t_exceeded},
            "pressure": {"in_range": check.p_in_range, "exceeded": check.p_exceeded},
        },
    }
    return render(request, "journal/card.html", context)


@operator_required
def measurement_create(request):
    """Регистрация замера с проверкой допустимого диапазона."""
    if request.method == "POST":
        form = MeasurementForm(request.POST)
        confirm = request.POST.get("confirm") == "1"
        if form.is_valid():
            data = form.cleaned_data
            try:
                measurement = services.create_measurement(
                    actor=request.user,
                    place=data["place"],
                    measured_at=data["measured_at"],
                    temperature=data["temperature"],
                    pressure=data["pressure"],
                    confirm_range=confirm,
                )
            except services.RangeConfirmationRequired as exc:
                check = services.check_values(exc.limit_version, exc.temperature, exc.pressure)
                messages.warning(
                    request,
                    "Значения выходят за пределы допустимого диапазона. "
                    "Подтвердите запись или исправьте введённые значения.",
                )
                return render(request, "journal/form.html", {
                    "form": form, "mode": "create", "range_check": check,
                    "need_confirm": True, "limits_table": _limits_table(),
                })
            except LimitVersion.DoesNotExist as exc:
                messages.error(request, str(exc))
                return render(request, "journal/form.html", {
                    "form": form, "mode": "create", "limits_table": _limits_table(),
                })
            messages.success(
                request,
                f"Замер № {measurement.pk} сохранён в журнале"
                + (" (с подтверждением выхода за диапазон)." if measurement.range_confirmed else "."),
            )
            return redirect("measurement_detail", pk=measurement.pk)
    else:
        form = MeasurementForm()
    return render(request, "journal/form.html", {
                    "form": form, "mode": "create", "limits_table": _limits_table(),
                })


@operator_required
def measurement_edit(request, pk: int):
    """Изменение записи с проверкой версии и сохранением истории."""
    measurement = get_object_or_404(Measurement.objects.select_related("place"), pk=pk)
    if measurement.is_deleted:
        messages.error(request, "Удалённую запись изменить нельзя.")
        return redirect("measurement_detail", pk=measurement.pk)

    if request.method == "POST":
        form = MeasurementForm(request.POST)
        confirm = request.POST.get("confirm") == "1"
        if form.is_valid():
            data = form.cleaned_data
            version = data.get("record_version") or measurement.version_no
            try:
                updated = services.update_measurement(
                    actor=request.user,
                    measurement=measurement,
                    expected_version=version,
                    place=data["place"],
                    measured_at=data["measured_at"],
                    temperature=data["temperature"],
                    pressure=data["pressure"],
                    confirm_range=confirm,
                )
            except services.RangeConfirmationRequired as exc:
                check = services.check_values(exc.limit_version, exc.temperature, exc.pressure)
                messages.warning(
                    request,
                    "Значения выходят за пределы допустимого диапазона. "
                    "Подтвердите изменение или исправьте значения.",
                )
                return render(request, "journal/form.html", {
                    "form": form, "mode": "edit", "measurement": measurement,
                    "range_check": check, "need_confirm": True,
                    "limits_table": _limits_table(),
                })
            except services.StaleRecord as exc:
                messages.error(request, str(exc))
                return redirect("measurement_detail", pk=measurement.pk)
            messages.success(request, f"Запись № {updated.pk} изменена (версия {updated.version_no}).")
            return redirect("measurement_detail", pk=updated.pk)
    else:
        form = MeasurementForm(initial={
            "place": measurement.place_id,
            "measured_at": timezone.localtime(measurement.measured_at),
            "temperature": measurement.temperature,
            "pressure": measurement.pressure,
            "record_version": measurement.version_no,
        })
    return render(request, "journal/form.html", {
        "form": form, "mode": "edit", "measurement": measurement,
        "limits_table": _limits_table(),
    })


@operator_required
def measurement_delete(request, pk: int):
    """Логическое удаление записи."""
    measurement = get_object_or_404(Measurement.objects.select_related("place"), pk=pk)
    if request.method == "POST":
        version = int(request.POST.get("record_version") or measurement.version_no)
        try:
            services.delete_measurement(
                actor=request.user, measurement=measurement, expected_version=version
            )
        except services.StaleRecord as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, f"Запись № {measurement.pk} помечена как удалённая.")
        return redirect("journal")
    return render(request, "journal/delete.html", {"measurement": measurement})


def _report_params(request):
    """Разбирает параметры графика и отчёта и готовит форму для показа."""
    form = ReportForm(request.GET or None)
    params = None
    if form.is_valid():
        data = form.cleaned_data
        params = analytics.ReportParams(
            place_id=data["place"].pk if data.get("place") else None,
            parameter=data["parameter"],
            date_from=data["date_from"],
            date_to=data["date_to"],
            preset=data.get("preset") or "week",
        )
    elif not request.GET:
        today = timezone.localdate()
        date_from, date_to = analytics.period_for_preset("week", today)
        first_place = MeasurementPlace.objects.order_by("id").first()
        params = analytics.ReportParams(
            first_place.pk if first_place else None,
            "temperature", date_from, date_to, "week",
        )

    if params is None:
        return form, None

    # Форма показывается с подставленными датами периода, чтобы пользователь
    # видел, за какой интервал построен график.
    display = ReportForm(initial={
        "place": params.place_id,
        "parameter": params.parameter,
        "preset": params.preset,
        "date_from": params.date_from,
        "date_to": params.date_to,
    })
    return display, params


@login_required
def charts(request):
    """Экран графиков и отчёта за период."""
    form, params = _report_params(request)
    context = {"form": form}
    if params is None:
        context["form_errors"] = "Проверьте параметры отбора."
        return render(request, "journal/charts.html", context)

    data = analytics.collect(params)
    query = request.GET.urlencode()
    context.update({
        "params": params,
        "data": data,
        "query": query,
        "chart_url": reverse("chart_image") + "?" + query,
        "export_png": reverse("chart_image") + "?" + query + "&format=png&download=1",
        "export_jpg": reverse("chart_image") + "?" + query + "&format=jpg&download=1",
        "export_xlsx": reverse("report_xlsx") + "?" + query,
    })
    return render(request, "journal/charts.html", context)


@login_required
def chart_image(request):
    """Отдаёт построенный график в формате PNG или JPEG."""
    form, params = _report_params(request)
    if params is None:
        return HttpResponseBadRequest("Некорректные параметры отбора.")
    data = analytics.collect(params)
    image_format = request.GET.get("format", "png").lower()
    if image_format not in ("png", "jpg"):
        image_format = "png"
    content = analytics.render_chart(data, image_format)
    if content is None:
        return HttpResponseBadRequest("За выбранный период замеры отсутствуют.")
    content_type = "image/png" if image_format == "png" else "image/jpeg"
    response = HttpResponse(content, content_type=content_type)
    if request.GET.get("download") == "1":
        name = f"chart.{ 'png' if image_format == 'png' else 'jpg'}"
        response["Content-Disposition"] = f'attachment; filename="{name}"'
    return response


@login_required
def reports(request):
    """Отчёт за период: строки выборки и статистика."""
    form, params = _report_params(request)
    context = {"form": form}
    if params is None:
        return render(request, "journal/reports.html", context)
    data = analytics.collect(params)
    context.update({
        "params": params,
        "data": data,
        "query": request.GET.urlencode(),
        "export_xlsx": reverse("report_xlsx") + "?" + request.GET.urlencode(),
    })
    return render(request, "journal/reports.html", context)


@login_required
def report_xlsx(request):
    """Выгрузка отчёта в Excel (листы «Замеры» и «Итоги»)."""
    form, params = _report_params(request)
    if params is None:
        return HttpResponseBadRequest("Некорректные параметры отбора.")
    data = analytics.collect(params)
    content = analytics.export_xlsx(data)
    response = HttpResponse(
        content,
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = 'attachment; filename="report.xlsx"'
    return response


@admin_required
def history(request):
    """История изменений: просмотр и фильтрация (только администратор)."""
    queryset = history_queryset()
    measurement_id = request.GET.get("measurement") or ""
    actor_id = request.GET.get("actor") or ""
    operation = request.GET.get("operation") or ""
    date_from = request.GET.get("date_from") or ""
    date_to = request.GET.get("date_to") or ""

    if measurement_id.isdigit():
        queryset = queryset.filter(measurement_id=int(measurement_id))
    if actor_id.isdigit():
        queryset = queryset.filter(actor_id=int(actor_id))
    if operation in dict(Operation.choices):
        queryset = queryset.filter(operation=operation)
    start, end = analytics.period_bounds(
        _parse_date(date_from), _parse_date(date_to)
    )
    if start:
        queryset = queryset.filter(changed_at__gte=start)
    if end:
        queryset = queryset.filter(changed_at__lt=end)

    queryset = queryset.order_by("-id")
    paginator = Paginator(queryset, 25)
    page = paginator.get_page(request.GET.get("page"))
    actors = ChangeHistory.objects.exclude(actor_id=None).values(
        "actor_id", "actor_name_snapshot"
    ).distinct().order_by("actor_name_snapshot")
    context = {
        "page_obj": page,
        "actors": actors,
        "operations": Operation.choices,
        "filters": {
            "measurement": measurement_id, "actor": actor_id, "operation": operation,
            "date_from": date_from, "date_to": date_to,
        },
        "total": queryset.count(),
    }
    return render(request, "journal/history.html", context)


def _parse_date(value):
    from datetime import datetime
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


@admin_required
def history_detail(request, pk: int):
    """История изменений конкретной записи."""
    measurement = get_object_or_404(
        Measurement.objects.select_related("place"), pk=pk
    )
    events = measurement.history.select_related("actor").order_by("-id")
    rows = [{"event": event, "changes": describe_changes(event)} for event in events]
    return render(request, "journal/history_detail.html", {
        "measurement": measurement, "rows": rows,
    })


@admin_required
def checks(request):
    """Результаты периодических проверок целостности истории."""
    results = IntegrityCheck.objects.all()[:50]
    return render(request, "journal/checks.html", {
        "results": results,
        "last": results[0] if results else None,
    })


@admin_required
@require_POST
def run_check(request):
    """Ручной запуск проверки целостности истории (аналог периодического задания)."""
    result = verify_chain()
    if result.is_valid:
        messages.success(
            request,
            f"Проверка выполнена: событий {result.event_count}, нарушений не обнаружено.",
        )
    else:
        messages.error(request, f"Обнаружено нарушение целостности: {result.diagnostic}")
    return redirect("checks")


@admin_required
def places(request):
    """Справочник мест замера и действующие версии норм."""
    items = MeasurementPlace.objects.all()
    rows = []
    for place in items:
        version = place.current_limit_version()
        rows.append({
            "place": place,
            "version": version,
            "measurements": place.measurements.count(),
        })
    return render(request, "journal/places.html", {"rows": rows})


@admin_required
def place_create(request):
    if request.method == "POST":
        form = PlaceForm(request.POST)
        if form.is_valid():
            place = form.save()
            messages.success(request, f"Место «{place}» добавлено. Задайте версию норм.")
            return redirect("limit_create")
    else:
        form = PlaceForm()
    return render(request, "journal/place_form.html", {"form": form, "mode": "create"})


@admin_required
def place_edit(request, pk: int):
    place = get_object_or_404(MeasurementPlace, pk=pk)
    if request.method == "POST":
        form = PlaceForm(request.POST, instance=place)
        if form.is_valid():
            form.save()
            messages.success(request, "Наименование места изменено.")
            return redirect("places")
    else:
        form = PlaceForm(instance=place)
    return render(request, "journal/place_form.html", {"form": form, "mode": "edit",
                                                       "place": place})


@admin_required
def limit_create(request):
    """Создание новой версии норм для места замера."""
    place = None
    place_id = request.GET.get("place")
    if place_id and place_id.isdigit():
        place = MeasurementPlace.objects.filter(pk=int(place_id)).first()

    if request.method == "POST":
        form = LimitVersionForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            try:
                version = services.create_limit_version(
                    place=data["place"], actor=request.user,
                    t_min=data["t_min"], t_max=data["t_max"],
                    p_min=data["p_min"], p_max=data["p_max"],
                    t_threshold=data["t_threshold"], p_threshold=data["p_threshold"],
                )
            except Exception as exc:  # ValidationError модели
                messages.error(request, str(exc))
            else:
                messages.success(
                    request,
                    f"Введена версия норм № {version.version_no} для «{version.place}».",
                )
                return redirect("places")
    else:
        initial = {}
        if place:
            last = place.current_limit_version()
            if last:
                initial = {
                    "t_min": last.t_min, "t_max": last.t_max,
                    "p_min": last.p_min, "p_max": last.p_max,
                    "t_threshold": last.t_threshold, "p_threshold": last.p_threshold,
                }
        form = LimitVersionForm(initial=initial, place=place)
    return render(request, "journal/limit_form.html", {"form": form, "place": place})
