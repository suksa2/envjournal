"""Тесты графиков и отчётов (4 проверки)."""
import io
from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from journal import analytics
from journal.services import create_measurement, delete_measurement

from .factories import make_place, make_user


class ReportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = make_user()
        cls.place = make_place("Место отчёта")
        now = timezone.now()
        cls.values = []
        for index, (temperature, pressure) in enumerate([
            (Decimal("20.0"), Decimal("100.0")),
            (Decimal("22.5"), Decimal("101.0")),
            (Decimal("25.0"), Decimal("102.0")),
        ]):
            measurement = create_measurement(
                actor=cls.user, place=cls.place,
                measured_at=now - timedelta(days=index),
                temperature=temperature, pressure=pressure,
            )
            cls.values.append((temperature, pressure, measurement))

    def _params(self):
        today = timezone.localdate()
        return analytics.ReportParams(
            place_id=self.place.pk, parameter="temperature",
            date_from=today - timedelta(days=7), date_to=today,
        )

    def test_chart_is_rendered_in_png_and_jpeg(self):
        """График строится по активным замерам и отдаётся в PNG и JPEG."""
        data = analytics.collect(self._params())
        png = analytics.render_chart(data, "png")
        jpg = analytics.render_chart(data, "jpg")
        self.assertTrue(png.startswith(b"\x89PNG"))
        self.assertTrue(jpg.startswith(b"\xff\xd8"))

        self.client.login(username="operator", password="operator12345")
        response = self.client.get(reverse("chart_image"), {
            "place": self.place.pk, "parameter": "temperature", "preset": "week",
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/png")

    def test_statistics_are_computed_for_period(self):
        """Статистика содержит среднее, минимальное и максимальное значения."""
        data = analytics.collect(self._params())
        self.assertEqual(data.temperature.count, 3)
        self.assertEqual(data.temperature.minimum, Decimal("20.000"))
        self.assertEqual(data.temperature.maximum, Decimal("25.000"))
        self.assertEqual(data.temperature.average, Decimal("22.500"))
        self.assertEqual(data.pressure.average, Decimal("101.000"))

    def test_excel_contains_both_sheets(self):
        """Книга Excel содержит листы «Замеры» и «Итоги» с данными отбора."""
        data = analytics.collect(self._params())
        content = analytics.export_xlsx(data)
        workbook = load_workbook(io.BytesIO(content))
        self.assertEqual(workbook.sheetnames, ["Замеры", "Итоги"])
        sheet = workbook["Замеры"]
        self.assertEqual(sheet.max_row, 4)   # заголовок + 3 замера
        self.assertEqual(sheet["A1"].value, "№")
        totals = workbook["Итоги"]
        values = {rank[0].value: rank[1].value for rank in totals.iter_rows(min_row=2)}
        self.assertEqual(values["Единица измерения"], "°C")
        self.assertEqual(values["Количество замеров"], 3)

    def test_deleted_measurements_are_excluded_from_report(self):
        """Удалённые записи не попадают в графики и отчёты."""
        measurement = self.values[-1][2]
        delete_measurement(actor=self.user, measurement=measurement,
                           expected_version=measurement.version_no)
        data = analytics.collect(self._params())
        self.assertEqual(data.temperature.count, 2)
        self.assertEqual(data.temperature.maximum, Decimal("22.500"))
