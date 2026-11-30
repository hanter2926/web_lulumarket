from io import BytesIO
from tempfile import TemporaryDirectory

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from .models import WebsiteSettings


class HomePageTests(TestCase):
    def test_homepage_renders_owner_links(self):
        response = self.client.get(reverse("home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse("owner_login"))
        self.assertContains(response, reverse("owner_register"))
        self.assertContains(response, reverse("reels_feed"))


def image_upload(name="logo.png", image_format="PNG"):
    image = Image.new("RGB", (48, 24), color=(83, 42, 167))
    content = BytesIO()
    image.save(content, format=image_format)
    return SimpleUploadedFile(
        name,
        content.getvalue(),
        content_type=f"image/{image_format.lower()}",
    )


class WebsiteBrandingAdminTests(TestCase):
    def setUp(self):
        self.admin_user = User.objects.create_superuser(
            username="branding-admin",
            email="admin@example.com",
            password="test-password",
        )
        self.client.force_login(self.admin_user)
        self.temp_media = TemporaryDirectory()
        self.settings_override = override_settings(
            MEDIA_ROOT=self.temp_media.name,
        )
        self.settings_override.enable()
        self.add_url = reverse("admin:oner_websitesettings_add")

    def tearDown(self):
        self.settings_override.disable()
        self.temp_media.cleanup()

    def test_admin_can_upload_and_replace_website_logo(self):
        response = self.client.post(
            self.add_url,
            {"logo": image_upload()},
        )

        self.assertEqual(response.status_code, 302)
        branding = WebsiteSettings.objects.get(pk=1)
        self.assertTrue(branding.logo.name.startswith("branding/logos/"))

        response = self.client.post(
            reverse(
                "admin:oner_websitesettings_change",
                kwargs={"object_id": branding.pk},
            ),
            {"logo": image_upload("replacement.webp", "WEBP")},
        )

        self.assertEqual(response.status_code, 302)
        branding.refresh_from_db()
        self.assertTrue(branding.logo.name.endswith(".webp"))

    def test_admin_rejects_non_image_upload(self):
        invalid_file = SimpleUploadedFile(
            "logo.txt",
            b"not an image",
            content_type="text/plain",
        )
        response = self.client.post(
            self.add_url,
            {"logo": invalid_file},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Upload a valid image")
        self.assertFalse(WebsiteSettings.objects.exists())

    def test_admin_rejects_image_with_mismatched_extension(self):
        response = self.client.post(
            self.add_url,
            {"logo": image_upload("logo.png", "JPEG")},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "file extension must match its image format")
        self.assertFalse(WebsiteSettings.objects.exists())

    def test_admin_rejects_oversized_logo(self):
        oversized_file = SimpleUploadedFile(
            "large.png",
            b"x" * (2 * 1024 * 1024 + 1),
            content_type="image/png",
        )
        response = self.client.post(
            self.add_url,
            {"logo": oversized_file},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Logo files must be 2 MB or smaller")
        self.assertFalse(WebsiteSettings.objects.exists())

    def test_admin_change_page_includes_logo_preview(self):
        branding = WebsiteSettings.objects.create(logo=image_upload())
        response = self.client.get(
            reverse(
                "admin:oner_websitesettings_change",
                kwargs={"object_id": branding.pk},
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Current logo preview")
        self.assertContains(response, branding.logo.url)


class WebsiteBrandingRenderingTests(TestCase):
    def test_default_brand_is_rendered_without_an_uploaded_logo(self):
        urls = [
            reverse("home"),
            reverse("customer_home"),
            reverse("restaurant_list"),
            reverse("reels_feed"),
        ]
        owner = User.objects.create_user(
            username="default-brand-owner",
            password="test-password",
        )
        self.client.force_login(owner)
        urls.append(reverse("owner_dashboard"))

        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "Zayaro")
                self.assertNotContains(response, 'class="brand-logo"')
                self.assertNotContains(response, "class=\"public-brand-logo\"")
                self.assertNotContains(response, "class=\"reels-brand-logo\"")

    def test_uploaded_brand_is_rendered_in_home_customer_owner_and_reels_nav(self):
        branding = WebsiteSettings.objects.create(logo=image_upload())
        urls = [
            reverse("home"),
            reverse("customer_home"),
            reverse("restaurant_list"),
            reverse("reels_feed"),
        ]
        owner = User.objects.create_user(
            username="branding-owner",
            password="test-password",
        )

        for url in urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, branding.logo.url)
                self.assertContains(response, 'alt="Zayaro"')

        self.client.force_login(owner)
        response = self.client.get(reverse("owner_dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, branding.logo.url)
        self.assertContains(response, "Owner")
