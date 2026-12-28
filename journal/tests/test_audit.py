"""Тесты истории изменений и контроля целостности (4 проверки)."""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from journal.audit import GENESIS_HASH, verify_chain
from journal.models import ChangeHistory, IntegrityCheck
from journal.services import (create_measurement, delete_measurement,
                              update_measurement)

from .factories import make_place, make_user


class AuditTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.place = make_place()
        self.measurement = create_measurement(
            actor=self.user, place=self.place, measured_at=timezone.now(),
            temperature=Decimal("24.0"), pressure=Decimal("100.0"),
        )

    def test_events_store_author_and_time(self):
        """Событие содержит автора, время действия и версию записи."""
        event = ChangeHistory.objects.get()
        self.assertEqual(event.actor_id, self.user.pk)
        self.assertEqual(event.actor_name_snapshot, self.user.username)
        self.assertIsNotNone(event.changed_at)
        self.assertEqual(event.previous_hash, GENESIS_HASH)
        self.assertEqual(len(event.entry_hash), 64)

    def test_update_stores_old_and_new_state(self):
        """Изменение сохраняет прежнее и новое состояние записи."""
        updated = update_measurement(
            actor=self.user, measurement=self.measurement,
            expected_version=self.measurement.version_no, place=self.place,
            measured_at=self.measurement.measured_at,
            temperature=Decimal("26.0"), pressure=Decimal("101.0"),
        )
        event = ChangeHistory.objects.get(operation="UPDATE")
        self.assertEqual(event.record_version, 2)
        self.assertEqual(event.old_values["temperature"], "24.000")
        self.assertEqual(event.new_values["temperature"], "26.000")
        self.assertEqual(event.measurement_id, updated.pk)

    def test_events_are_protected_from_edit_and_delete(self):
        """Записи истории защищены от изменения и удаления средствами модели."""
        event = ChangeHistory.objects.get()
        event.operation = "DELETE"
        with self.assertRaises(ValidationError):
            event.save()
        with self.assertRaises(ValidationError):
            event.delete()

    def test_chain_detects_tampering(self):
        """Изменение события в обход приложения обнаруживается проверкой цепочки."""
        delete_measurement(actor=self.user, measurement=self.measurement,
                           expected_version=self.measurement.version_no)
        good = verify_chain()
        self.assertTrue(good.is_valid)
        self.assertEqual(good.event_count, 2)

        # подмена содержимого события напрямую в базе
        ChangeHistory.objects.filter(operation="DELETE").update(
            actor_name_snapshot="подменённый автор"
        )
        bad = verify_chain()
        self.assertFalse(bad.is_valid)
        self.assertIn("не соответствует содержимому", bad.diagnostic)
        self.assertFalse(IntegrityCheck.objects.first().is_valid)
