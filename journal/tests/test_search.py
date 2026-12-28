"""Тесты поиска и фильтрации журнала (4 проверки)."""
from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from journal.models import Measurement
from journal.repository import JournalFilter, journal_queryset
from journal.services import create_measurement, delete_measurement

from .factories import make_place, make_user


class SearchTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = make_user()
        cls.place_a = make_place("Место А")
        cls.place_b = make_place("Место Б")
        now = timezone.now()
        cls.m1 = create_measurement(actor=cls.user, place=cls.place_a,
                                    measured_at=now - timedelta(days=2),
                                    temperature=Decimal("20.0"), pressure=Decimal("100.0"))
        cls.m2 = create_measurement(actor=cls.user, place=cls.place_a,
                                    measured_at=now - timedelta(days=1),
                                    temperature=Decimal("35.0"), pressure=Decimal("110.0"))
        cls.m3 = create_measurement(actor=cls.user, place=cls.place_b,
                                    measured_at=now, temperature=Decimal("22.0"),
                                    pressure=Decimal("95.0"))

    def test_search_by_place(self):
        """Поиск по месту замера возвращает только записи этого места."""
        result = journal_queryset(JournalFilter(place_id=self.place_a.pk))
        self.assertEqual(set(result.values_list("pk", flat=True)),
                         {self.m1.pk, self.m2.pk})

    def test_search_by_value_and_range(self):
        """Поиск по значению и фильтрация по диапазону температуры."""
        exact = journal_queryset(JournalFilter(temperature="22"))
        self.assertEqual([m.pk for m in exact], [self.m3.pk])

        ranged = journal_queryset(JournalFilter(t_min="30", t_max="40"))
        self.assertEqual([m.pk for m in ranged], [self.m2.pk])

    def test_search_by_period(self):
        """Поиск по дате: период [начало, конец) включает конечную дату."""
        today = timezone.localdate()
        result = journal_queryset(JournalFilter(date_from=today - timedelta(days=1),
                                                date_to=today))
        self.assertEqual(set(result.values_list("pk", flat=True)), {self.m2.pk, self.m3.pk})

    def test_deleted_record_excluded_from_journal(self):
        """Логическое удаление исключает запись из обычных выборок."""
        delete_measurement(actor=self.user, measurement=self.m3,
                           expected_version=self.m3.version_no)
        result = journal_queryset(JournalFilter())
        self.assertNotIn(self.m3.pk, result.values_list("pk", flat=True))
        with_deleted = journal_queryset(JournalFilter(include_deleted=True))
        self.assertIn(self.m3.pk, with_deleted.values_list("pk", flat=True))
        self.assertTrue(Measurement.objects.get(pk=self.m3.pk).is_deleted)
