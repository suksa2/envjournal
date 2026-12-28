"""Тесты доступа, ролей и выхода из системы (5 проверок)."""
from django.test import TestCase
from django.urls import reverse

from journal.models import Role, User


class AccessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.operator = User.objects.create_user(
            username="operator", password="operator12345", role=Role.OPERATOR
        )
        cls.admin = User.objects.create_user(
            username="admin", password="admin12345", role=Role.ADMIN
        )

    def test_journal_requires_login_and_is_open_for_operator(self):
        """Журнал доступен только после входа и открывается оператору."""
        response = self.client.get(reverse("journal"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])

        self.client.login(username="operator", password="operator12345")
        self.assertEqual(self.client.get(reverse("journal")).status_code, 200)

    def test_logout_returns_to_login(self):
        """Выход выполняется формой (POST) и возвращает на экран входа."""
        self.client.login(username="operator", password="operator12345")
        page = self.client.get(reverse("journal")).content.decode("utf-8")
        self.assertIn('action="/logout/"', page)
        self.assertIn('method="post"', page)

        response = self.client.post(reverse("logout"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("login"))
        self.assertEqual(self.client.get(reverse("journal")).status_code, 302)

    def test_operator_cannot_open_admin_sections(self):
        """Оператору закрыты история, проверки целостности и справочник мест."""
        self.client.login(username="operator", password="operator12345")
        self.assertEqual(self.client.get(reverse("history")).status_code, 403)
        self.assertEqual(self.client.get(reverse("checks")).status_code, 403)
        self.assertEqual(self.client.get(reverse("places")).status_code, 403)

    def test_admin_can_open_admin_sections(self):
        """Администратор открывает историю, проверки и справочник мест."""
        self.client.login(username="admin", password="admin12345")
        self.assertEqual(self.client.get(reverse("history")).status_code, 200)
        self.assertEqual(self.client.get(reverse("checks")).status_code, 200)
        self.assertEqual(self.client.get(reverse("places")).status_code, 200)

    def test_admin_menu_hides_admin_links_from_operator(self):
        """В меню оператора нет ссылок на разделы администратора."""
        self.client.login(username="operator", password="operator12345")
        page = self.client.get(reverse("journal")).content.decode("utf-8")
        self.assertNotIn(reverse("history"), page)
        self.assertNotIn(reverse("checks"), page)
