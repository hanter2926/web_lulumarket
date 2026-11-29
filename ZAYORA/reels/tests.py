from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import MetaAPIUsage, Reel, ReelSource
from .services import MetaAPIError, get_oembed_html, refresh_source


class ReelDiscoveryTests(TestCase):
    @override_settings(
        META_INSTAGRAM_USER_ID="17841400000000000",
        META_INSTAGRAM_ACCESS_TOKEN="test-token",
    )
    @patch("reels.services.graph_get")
    def test_refresh_stores_only_video_reel_permalinks_and_deduplicates(self, graph_get):
        reel_result = {
            "id": "1001",
            "media_type": "VIDEO",
            "permalink": "https://www.instagram.com/reel/Abc123/",
            "timestamp": "2026-11-29T10:00:00+0000",
        }
        graph_get.side_effect = [
            {"data": []},
            {"data": [{"id": "hashtag-1"}]},
            {
                "data": [
                    reel_result,
                    {
                        "id": "1002",
                        "media_type": "VIDEO",
                        "permalink": "https://www.instagram.com/p/not-a-reel/",
                    },
                    {
                        "id": "1003",
                        "media_type": "IMAGE",
                        "permalink": "https://www.instagram.com/reel/image/",
                    },
                ]
            },
            {"data": [reel_result]},
        ]
        source = ReelSource.objects.create(hashtag="food")

        stored = refresh_source(source)

        self.assertEqual(stored, 1)
        self.assertEqual(Reel.objects.count(), 1)
        reel = Reel.objects.get()
        self.assertEqual(reel.instagram_media_id, "1001")
        self.assertEqual(list(reel.sources.all()), [source])
        self.assertGreater(reel.expires_at, timezone.now())
        self.assertEqual(graph_get.call_count, 4)

    @override_settings(META_APP_ID="app-id", META_APP_SECRET="app-secret")
    @patch(
        "reels.services.graph_get",
        return_value={
            "provider_name": "Instagram",
            "type": "rich",
            "html": '<blockquote class="instagram-media">Embed</blockquote>',
        },
    )
    def test_oembed_requests_only_the_stored_official_reel_url(self, graph_get):
        html = get_oembed_html("https://www.instagram.com/reel/Abc123/")

        self.assertIn("instagram-media", html)
        self.assertEqual(graph_get.call_args.args[0], "/instagram_oembed")
        self.assertEqual(
            graph_get.call_args.args[1]["url"],
            "https://www.instagram.com/reel/Abc123/",
        )

    @override_settings(META_APP_ID="app-id", META_APP_SECRET="app-secret")
    @patch("reels.services.graph_get")
    def test_oembed_rejects_non_instagram_urls_before_request(self, graph_get):
        with self.assertRaises(MetaAPIError):
            get_oembed_html("https://example.com/reel/Abc123/")
        graph_get.assert_not_called()

    @override_settings(META_APP_ID="app-id", META_APP_SECRET="app-secret")
    @patch("reels.services.graph_get")
    def test_oembed_local_budget_stops_requests_before_meta_limit(self, graph_get):
        now = timezone.now().isoformat()
        MetaAPIUsage.objects.create(
            key="oembed",
            request_timestamps=[now] * 900,
        )

        with self.assertRaises(MetaAPIError) as error:
            get_oembed_html("https://www.instagram.com/reel/Abc123/")

        self.assertEqual(error.exception.status_code, 429)
        graph_get.assert_not_called()


class ReelFeedApiTests(TestCase):
    def create_reels(self, count):
        now = timezone.now()
        return [
            Reel.objects.create(
                instagram_media_id=str(index),
                permalink=f"https://www.instagram.com/reel/Code{index}/",
                expires_at=now + timedelta(hours=12),
            )
            for index in range(count)
        ]

    def test_feed_paginates_a_random_snapshot_without_repeating_items(self):
        self.create_reels(7)
        url = reverse("reels_feed_api")

        first_page = self.client.get(url)
        self.assertEqual(first_page.status_code, 200)
        self.assertEqual(len(first_page.json()["results"]), 5)
        cursor = first_page.json()["next_cursor"]
        self.assertTrue(cursor)

        second_page = self.client.get(url, {"cursor": cursor})
        self.assertEqual(second_page.status_code, 200)
        first_ids = {item["id"] for item in first_page.json()["results"]}
        second_ids = {item["id"] for item in second_page.json()["results"]}
        self.assertEqual(len(second_ids), 2)
        self.assertFalse(first_ids & second_ids)
        self.assertIsNone(second_page.json()["next_cursor"])

    def test_invalid_feed_cursor_is_rejected(self):
        response = self.client.get(
            reverse("reels_feed_api"),
            {"cursor": "not-a-valid-cursor"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"], "invalid_cursor")

    @override_settings(
        META_INSTAGRAM_USER_ID="",
        META_INSTAGRAM_ACCESS_TOKEN="",
    )
    def test_empty_feed_reports_missing_meta_setup(self):
        response = self.client.get(reverse("reels_feed_api"))
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["error"], "meta_not_configured")

    @override_settings(META_APP_ID="", META_APP_SECRET="")
    def test_embed_requires_server_side_meta_configuration(self):
        reel = self.create_reels(1)[0]
        response = self.client.get(
            reverse("reels_embed_api", args=(reel.pk,))
        )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["error"], "meta_not_configured")

    def test_expired_reel_cannot_be_embedded(self):
        reel = Reel.objects.create(
            instagram_media_id="expired",
            permalink="https://www.instagram.com/reel/Expired/",
            expires_at=timezone.now() - timedelta(seconds=1),
        )
        response = self.client.get(
            reverse("reels_embed_api", args=(reel.pk,))
        )
        self.assertEqual(response.status_code, 404)

    def test_reels_page_renders_navigation_and_external_embed_loader_is_deferred(self):
        response = self.client.get(reverse("reels_feed"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Mobile navigation")
        self.assertContains(response, "reels/js/feed.js")
        self.assertNotContains(response, "<script>")
