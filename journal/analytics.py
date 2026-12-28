"""Графики, статистика и выгрузка отчётов.

Графики строятся на сервере библиотекой Matplotlib (backend Agg) и отдаются
браузеру как PNG или JPEG. Отчёт формируется по тому же отбору, что и график,
и выгружается в книгу Excel с листами «Замеры» и «Итоги» (openpyxl).
"""
import io
import os
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.conf import settings

# Кеш шрифтов Matplotlib должен располагаться в каталоге проекта, иначе на
# машинах с ограниченными правами импорт библиотеки завершается предупреждением.
os.environ.setdefault("MPLCONFIGDIR", str(settings.BASE_DIR / ".cache" / "matplotlib"))

import matplotlib

matplotlib.use("Agg")

import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
from django.utils import timezone  # noqa: E402
from openpyxl import Workbook  # noqa: E402
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side  # noqa: E402
from openpyxl.utils import get_column_letter  # noqa: E402

from .models import MeasurementPlace, Operation  # noqa: E402
from .repository import period_bounds, period_measurements  # noqa: E402

TEMP = "temperature"
PRESS = "pressure"
PARAMETERS = {
    TEMP: {"title": "Температура", "unit": settings.TEMPERATURE_UNIT, "color": "#c2410c"},
    PRESS: {"title": "Давление", "unit": settings.PRESSURE_UNIT, "color": "#1d4ed8"},
}

PERIOD_PRESETS = {
    "day": "За сутки",
    "week": "За неделю",
    "month": "За месяц",
    "custom": "Произвольный интервал",
}


@dataclass
class ReportParams:
    place_id: int | None
    parameter: str
    date_from: date
    date_to: date
    preset: str = "week"

    @property
    def parameter_title(self) -> str:
        return PARAMETERS[self.parameter]["title"]

    @property
    def unit(self) -> str:
        return PARAMETERS[self.parameter]["unit"]

    @property
    def place_title(self) -> str:
        if not self.place_id:
            return "Все места замеров"
        place = MeasurementPlace.objects.filter(pk=self.place_id).first()
        return place.name if place else "Все места замеров"

    def as_dict(self) -> dict:
        return {
            "place": self.place_title,
            "parameter": self.parameter_title,
            "unit": self.unit,
            "date_from": self.date_from.isoformat(),
            "date_to": self.date_to.isoformat(),
        }


def period_for_preset(preset: str, ref: date | None = None) -> tuple[date, date]:
    ref = ref or timezone.localdate()
    if preset == "day":
        return ref, ref
    if preset == "month":
        return ref - timedelta(days=29), ref
    return ref - timedelta(days=6), ref


@dataclass
class Statistics:
    count: int = 0
    average: Decimal | None = None
    minimum: Decimal | None = None
    maximum: Decimal | None = None
    exceeded: int = 0

    @property
    def has_data(self) -> bool:
        return self.count > 0


@dataclass
class ReportData:
    params: ReportParams
    measurements: list = field(default_factory=list)
    temperature: Statistics = field(default_factory=Statistics)
    pressure: Statistics = field(default_factory=Statistics)

    @property
    def is_empty(self) -> bool:
        return not self.measurements


def collect(params: ReportParams) -> ReportData:
    start, end = period_bounds(params.date_from, params.date_to)
    queryset = period_measurements(params.place_id, start, end)
    measurements = list(queryset)
    data = ReportData(params=params, measurements=measurements)
    data.temperature = _statistics(measurements, TEMP)
    data.pressure = _statistics(measurements, PRESS)
    return data


def _statistics(measurements, attribute: str) -> Statistics:
    if not measurements:
        return Statistics()
    values = [getattr(m, attribute) for m in measurements]
    exceeded_flag = "t_exceeded" if attribute == TEMP else "p_exceeded"
    exceeded = 0
    for m in measurements:
        exceedance = getattr(m, "exceedance", None)
        if exceedance and getattr(exceedance, exceeded_flag):
            exceeded += 1
    return Statistics(
        count=len(values),
        average=(sum(values) / len(values)).quantize(Decimal("0.001")),
        minimum=min(values),
        maximum=max(values),
        exceeded=exceeded,
    )


def _format_value(value: Decimal) -> str:
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return text or "0"


def render_chart(data: ReportData, image_format: str = "png") -> bytes | None:
    """Строит линейный график с точками и подписями значений."""
    if data.is_empty:
        return None

    params = data.params
    meta = PARAMETERS[params.parameter]
    attribute = params.parameter
    times = [m.measured_at for m in data.measurements]
    values = [float(getattr(m, attribute)) for m in data.measurements]
    labels = [_format_value(getattr(m, attribute)) for m in data.measurements]
    exceedance_flags = []
    for m in data.measurements:
        exceedance = getattr(m, "exceedance", None)
        flag = False
        if exceedance:
            flag = exceedance.t_exceeded if attribute == TEMP else exceedance.p_exceeded
        exceedance_flags.append(flag)

    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "font.size": 9,
        "axes.edgecolor": "#9aa3af",
        "axes.labelcolor": "#111827",
        "text.color": "#111827",
    })
    fig_width = 10.0
    fig_height = 4.6
    fig, ax = plt.subplots(figsize=(fig_width, fig_height), dpi=150)
    ax.set_facecolor("#ffffff")
    fig.patch.set_facecolor("#ffffff")

    ax.plot(times, values, color=meta["color"], linewidth=1.6, zorder=2,
            label=f"{meta['title']}, {meta['unit']}")
    ax.scatter(times, values, s=26, color=meta["color"], zorder=3, edgecolor="white",
               linewidth=0.6)
    exceeded_times = [t for t, flag in zip(times, exceedance_flags) if flag]
    exceeded_values = [v for v, flag in zip(values, exceedance_flags) if flag]
    if exceeded_times:
        ax.scatter(exceeded_times, exceeded_values, s=64, facecolor="none",
                   edgecolor="#dc2626", linewidth=1.4, zorder=4,
                   label="Превышение порога")

    last = data.measurements[0].limit_version
    ax.axhline(float(last.t_threshold if attribute == TEMP else last.p_threshold),
               color="#dc2626", linestyle="--", linewidth=0.9, zorder=1,
               label="Порог")

    if len(times) <= 25:
        for x, y, label in zip(times, values, labels):
            ax.annotate(label, (x, y), textcoords="offset points", xytext=(0, 8),
                        ha="center", fontsize=7.5, color="#374151")

    ax.set_title(
        f"{meta['title']} ({meta['unit']}): {params.place_title}, "
        f"{params.date_from:%d.%m.%Y}–{params.date_to:%d.%m.%Y}",
        fontsize=11, loc="left", pad=12,
    )
    ax.set_xlabel("Дата и время замера")
    ax.set_ylabel(f"{meta['title']}, {meta['unit']}")
    ax.grid(True, linestyle=":", linewidth=0.6, color="#d1d5db")
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)

    if (params.date_to - params.date_from).days >= 1:
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%d.%m"))
    else:
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
    fig.autofmt_xdate(rotation=0, ha="center")
    ax.legend(loc="upper left", fontsize=8, frameon=False)
    fig.tight_layout()

    buffer = io.BytesIO()
    if image_format == "jpg":
        fig.savefig(buffer, format="jpeg", dpi=150, facecolor="#ffffff")
    else:
        fig.savefig(buffer, format="png", dpi=150, facecolor="#ffffff")
    plt.close(fig)
    return buffer.getvalue()


HEADER_FILL = PatternFill("solid", fgColor="1F3864")
HEADER_FONT = Font(bold=True, color="FFFFFF", name="Calibri", size=11)
THIN = Side(style="thin", color="BFC5CE")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def export_xlsx(data: ReportData) -> bytes:
    """Книга Excel: лист «Замеры» с отобранными строками и лист «Итоги»."""
    params = data.params
    workbook = Workbook()

    sheet = workbook.active
    sheet.title = "Замеры"
    headers = ["№", "Дата", "Время", "Место замера",
               f"Температура, {settings.TEMPERATURE_UNIT}",
               f"Давление, {settings.PRESSURE_UNIT}",
               "Версия норм", "Статус"]
    sheet.append(headers)
    for cell in sheet[1]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = BORDER

    for m in data.measurements:
        sheet.append([
            m.pk,
            m.measured_at.astimezone(timezone.get_current_timezone()).strftime("%d.%m.%Y"),
            m.measured_at.astimezone(timezone.get_current_timezone()).strftime("%H:%M"),
            m.place.name,
            float(m.temperature),
            float(m.pressure),
            m.limit_version.version_no,
            m.status_title,
        ])
    for row in sheet.iter_rows(min_row=2, max_row=sheet.max_row):
        for cell in row:
            cell.border = BORDER
            cell.alignment = Alignment(vertical="center",
                                       horizontal="center" if cell.column in (1, 2, 3, 7, 8) else "left")
        row[4].number_format = "0.000"
        row[5].number_format = "0.000"

    widths = [7, 12, 8, 34, 18, 16, 12, 14]
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.freeze_panes = "A2"

    totals = workbook.create_sheet("Итоги")
    totals.append(["Показатель", "Температура", "Давление"])
    for cell in totals[1]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = BORDER

    rows = [
        ("Единица измерения", settings.TEMPERATURE_UNIT, settings.PRESSURE_UNIT),
        ("Количество замеров", data.temperature.count, data.pressure.count),
        ("Среднее значение", _num(data.temperature.average), _num(data.pressure.average)),
        ("Минимальное значение", _num(data.temperature.minimum), _num(data.pressure.minimum)),
        ("Максимальное значение", _num(data.temperature.maximum), _num(data.pressure.maximum)),
        ("Превышений порога", data.temperature.exceeded, data.pressure.exceeded),
    ]
    for name, t_value, p_value in rows:
        totals.append([name, t_value, p_value])
    for row in totals.iter_rows(min_row=2, max_row=totals.max_row):
        for cell in row:
            cell.border = BORDER
            cell.alignment = Alignment(horizontal="center" if cell.column > 1 else "left",
                                       vertical="center")
        if row[0].value in ("Среднее значение", "Минимальное значение", "Максимальное значение"):
            for cell in row[1:]:
                cell.number_format = "0.000"

    totals.append([])
    totals.append(["Параметры отбора", ""])
    totals.append(["Место замера", params.place_title])
    totals.append(["Параметр", params.parameter_title])
    totals.append(["Начало периода", params.date_from.strftime("%d.%m.%Y")])
    totals.append(["Окончание периода", params.date_to.strftime("%d.%m.%Y")])
    totals.append(["Сформирован", timezone.localtime().strftime("%d.%m.%Y %H:%M")])
    for row in totals.iter_rows(min_row=totals.max_row - 5, max_row=totals.max_row):
        row[0].font = Font(bold=row[0].row == totals.max_row - 6)
        row[0].alignment = Alignment(horizontal="left", vertical="center")

    totals.column_dimensions["A"].width = 30
    totals.column_dimensions["B"].width = 20
    totals.column_dimensions["C"].width = 20

    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _num(value):
    return float(value) if value is not None else "—"


def dashboard_series(days: int = 14):
    """Данные мини-графика на рабочем столе: число замеров и превышений по дням."""
    today = timezone.localdate()
    start = today - timedelta(days=days - 1)
    start_dt, end_dt = period_bounds(start, today)
    measurements = list(period_measurements(None, start_dt, end_dt))
    per_day = {}
    for m in measurements:
        day = timezone.localtime(m.measured_at).date()
        bucket = per_day.setdefault(day, {"count": 0, "exceeded": 0})
        bucket["count"] += 1
        if m.has_exceedance:
            bucket["exceeded"] += 1
    labels, counts, exceeded = [], [], []
    for offset in range(days):
        day = start + timedelta(days=offset)
        labels.append(day.strftime("%d.%m"))
        bucket = per_day.get(day, {"count": 0, "exceeded": 0})
        counts.append(bucket["count"])
        exceeded.append(bucket["exceeded"])
    return {"labels": labels, "counts": counts, "exceeded": exceeded}
