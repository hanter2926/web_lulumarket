import re
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError
from django.db import models


_HASHTAG_PATTERN = re.compile(r"^[A-Za-z0-9_]{1,100}$")
_REEL_PATH_PATTERN = re.compile(r"^/reel/[A-Za-z0-9_-]+/?$")


class ReelSource(models.Model):
    hashtag = models.CharField(max_length=100, unique=True)
    hashtag_id = models.CharField(max_length=100, blank=True)
    is_active = models.BooleanField(default=True)
    last_queried_at = models.DateTimeField(null=True, blank=True)
    next_refresh_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("hashtag",)

    def clean(self):
        normalized = self.hashtag.strip().lstrip("#").lower()
        if not _HASHTAG_PATTERN.fullmatch(normalized):
            raise ValidationError(
                {"hashtag": "Use a hashtag containing only letters, numbers, or underscores."}
            )
        self.hashtag = normalized

    def __str__(self):
        return f"#{self.hashtag}"


class Reel(models.Model):
    instagram_media_id = models.CharField(max_length=100, unique=True)
    permalink = models.URLField(max_length=500)
    published_at = models.DateTimeField(null=True, blank=True)
    discovered_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(db_index=True)
    sources = models.ManyToManyField(
        ReelSource,
        related_name="reels",
        blank=True,
    )

    class Meta:
        ordering = ("-published_at", "-pk")

    def clean(self):
        parsed = urlsplit(self.permalink)
        if (
            parsed.scheme != "https"
            or parsed.hostname not in {"instagram.com", "www.instagram.com"}
            or parsed.query
            or parsed.fragment
            or not _REEL_PATH_PATTERN.fullmatch(parsed.path)
        ):
            raise ValidationError(
                {"permalink": "Only official Instagram Reel permalinks are accepted."}
            )

    def __str__(self):
        return f"Instagram Reel {self.instagram_media_id}"


class MetaAPIUsage(models.Model):
    key = models.CharField(max_length=32, unique=True)
    request_timestamps = models.JSONField(default=list, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Meta API usage: {self.key}"
