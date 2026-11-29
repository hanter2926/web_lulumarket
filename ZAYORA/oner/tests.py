from django.test import SimpleTestCase
from django.urls import reverse


class HomePageTests(SimpleTestCase):
    def test_homepage_renders_owner_links(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse("owner_login"))
        self.assertContains(response, reverse("owner_register"))
        self.assertContains(response, reverse("reels_feed"))
