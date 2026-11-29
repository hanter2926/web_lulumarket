from django.template.loader import render_to_string
from django.test import SimpleTestCase

from .urls import urlpatterns


class ProjectStructureTests(SimpleTestCase):
    def test_food_routes_are_unique(self):
        routes = [str(pattern.pattern) for pattern in urlpatterns]
        names = [pattern.name for pattern in urlpatterns]

        self.assertEqual(len(routes), len(set(routes)))
        self.assertEqual(len(names), len(set(names)))

    def test_owner_login_template_has_one_credential_pair(self):
        content = render_to_string("food/owner_login.html")

        self.assertEqual(content.count('name="username"'), 1)
        self.assertEqual(content.count('name="password"'), 1)
        self.assertEqual(content.count("<form"), 1)

    def test_owner_registration_template_has_one_form(self):
        content = render_to_string("food/owner_register.html")

        self.assertEqual(content.count('name="username"'), 1)
        self.assertEqual(content.count('name="email"'), 1)
        self.assertEqual(content.count('name="password"'), 1)
        self.assertEqual(content.count("<form"), 1)
