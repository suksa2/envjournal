"""Тесты регистрации замеров и проверки диапазонов (7 проверок)."""
from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from journal.models import ChangeHistory, Exceedance, Measurement
from journal.services import (RangeConfirmationRequired, StaleRecord, check_values,
                              create_measurement, update_measurement)

from .factories import make_place, make_user


class MeasurementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = make_user()
        cls.place = make_place()
        cls.limit = cls.place.current_limit_version()

    def test_registration_saves_measurement_and_history(self):
        """Ввод показаний сохраняет запись и событие CREATE."""
        measurement = create_measurement(
            actor=self.user, place=self.place, measured_at=timezone.now(),
            temperature=Decimal("24.5"), pressure=Decimal("101.0"),
        )
        self.assertEqual(Measurement.objects.count(), 1)
        event = ChangeHistory.objects.get()
        self.assertEqual(event.operation, "CREATE")
        self.assertEqual(event.record_version, 1)
        self.assertFalse(measurement.range_confirmed)
        self.assertFalse(Exceedance.objects.exists())

    def test_out_of_range_requires_confirmation(self):
        """Значение вне допустимого диапазона не сохраняется без подтверждения."""
        with self.assertRaises(RangeConfirmationRequired):
            create_measurement(
                actor=self.user, place=self.place, measured_at=timezone.now(),
                temperature=Decimal("75.0"), pressure=Decimal("101.0"),
            )
        self.assertFalse(Measurement.objects.exists())

        self.client.login(username="operator", password="operator12345")
        response = self.client.post(reverse("measurement_create"), {
            "place": self.place.pk,
            "measured_at": timezone.localtime().strftime("%Y-%m-%dT%H:%M"),
            "temperature": "75.0",
            "pressure": "101.0",
        })
        self.assertContains(response, "Подтвердить и сохранить")
        self.assertFalse(Measurement.objects.exists())

    def test_confirmed_out_of_range_is_saved(self):
        """Подтверждённое отклонение сохраняется с признаком range_confirmed."""
        self.client.login(username="operator", password="operator12345")
        response = self.client.post(reverse("measurement_create"), {
            "place": self.place.pk,
            "measured_at": timezone.localtime().strftime("%Y-%m-%dT%H:%M"),
            "temperature": "75.0",
            "pressure": "101.0",
            "confirm": "1",
        }, follow=True)
        self.assertEqual(response.status_code, 200)
        measurement = Measurement.objects.get()
        self.assertTrue(measurement.range_confirmed)
        self.assertTrue(measurement.temperature_exceeded)

    def test_confirmation_reset_after_correction(self):
        """После исправления значений в диапазон признак подтверждения сбрасывается."""
        measurement = create_measurement(
            actor=self.user, place=self.place, measured_at=timezone.now(),
            temperature=Decimal("75.0"), pressure=Decimal("101.0"), confirm_range=True,
        )
        self.assertTrue(measurement.range_confirmed)
        updated = update_measurement(
            actor=self.user, measurement=measurement,
            expected_version=measurement.version_no, place=self.place,
            measured_at=measurement.measured_at,
            temperature=Decimal("25.0"), pressure=Decimal("101.0"),
        )
        self.assertFalse(updated.range_confirmed)
        self.assertEqual(updated.version_no, 2)

    def test_threshold_equality_is_not_exceedance(self):
        """Равенство порогу не считается превышением, значение выше порога — считается."""
        at_threshold = check_values(self.limit, Decimal("30.000"), Decimal("105.000"))
        self.assertFalse(at_threshold.t_exceeded)
        self.assertFalse(at_threshold.p_exceeded)
        self.assertTrue(at_threshold.t_in_range)

        above = check_values(self.limit, Decimal("30.001"), Decimal("105.001"))
        self.assertTrue(above.t_exceeded)
        self.assertTrue(above.p_exceeded)

    def test_both_parameters_create_single_exceedance_record(self):
        """При превышении обоих параметров создаётся одна запись с двумя признаками."""
        measurement = create_measurement(
            actor=self.user, place=self.place, measured_at=timezone.now(),
            temperature=Decimal("45.0"), pressure=Decimal("115.0"),
        )
        self.assertEqual(Exceedance.objects.count(), 1)
        exceedance = Exceedance.objects.get()
        self.assertEqual(exceedance.measurement_id, measurement.pk)
        self.assertTrue(exceedance.t_exceeded)
        self.assertTrue(exceedance.p_exceeded)

    def test_stale_version_is_rejected(self):
        """Устаревшая версия записи отклоняется при редактировании."""
        measurement = create_measurement(
            actor=self.user, place=self.place, measured_at=timezone.now(),
            temperature=Decimal("24.0"), pressure=Decimal("100.0"),
        )
        update_measurement(
            actor=self.user, measurement=measurement,
            expected_version=measurement.version_no, place=self.place,
            measured_at=measurement.measured_at,
            temperature=Decimal("25.0"), pressure=Decimal("101.0"),
        )
        with self.assertRaises(StaleRecord):
            update_measurement(
                actor=self.user, measurement=measurement, expected_version=1,
                place=self.place, measured_at=measurement.measured_at,
                temperature=Decimal("26.0"), pressure=Decimal("102.0"),
            )
        self.assertEqual(Measurement.objects.get().version_no, 2)
