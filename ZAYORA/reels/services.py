import json
import re
from datetime import timedelta
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .models import MetaAPIUsage, Reel, ReelSource


_GRAPH_VERSION_PATTERN = re.compile(r"^v\d+\.\d+$")
_HASHTAG_PATTERN = re.compile(r"^[a-z0-9_]{1,100}$")
_REEL_PATH_PATTERN = re.compile(r"^/reel/[A-Za-z0-9_-]+/?$")
_REQUEST_TIMEOUT_SECONDS = 10
_MAX_RESPONSE_BYTES = 1_000_000
_REFRESH_INTERVAL = timedelta(hours=24)
_MEDIA_TTL = timedelta(hours=24)
_OEMBED_LOCAL_LIMIT = 900
_OEMBED_WINDOW = timedelta(hours=1)


class MetaConfigurationError(Exception):
    pass


class MetaAPIError(Exception):
    def __init__(self, message, status_code=None, retry_after=None):
        super().__init__(message)
        self.status_code = status_code
        self.retry_after = retry_after


def _configured_graph_token():
    token = settings.META_INSTAGRAM_ACCESS_TOKEN
    user_id = settings.META_INSTAGRAM_USER_ID
    version = settings.META_GRAPH_API_VERSION
    if not token or not user_id:
        raise MetaConfigurationError(
            "Instagram API credentials and a connected professional account are not configured."
        )
    if not str(user_id).isdigit():
        raise MetaConfigurationError("META_INSTAGRAM_USER_ID must be numeric.")
    if not _GRAPH_VERSION_PATTERN.fullmatch(version):
        raise MetaConfigurationError("META_GRAPH_API_VERSION has an invalid format.")
    return str(token), str(user_id), version


def graph_get(path, params, access_token):
    version = settings.META_GRAPH_API_VERSION
    if not _GRAPH_VERSION_PATTERN.fullmatch(version):
        raise MetaConfigurationError("META_GRAPH_API_VERSION has an invalid format.")

    query = dict(params)
    query["access_token"] = access_token
    url = f"https://graph.facebook.com/{version}{path}?{urlencode(query)}"
    request = Request(url, headers={"Accept": "application/json"})

    try:
        with urlopen(request, timeout=_REQUEST_TIMEOUT_SECONDS) as response:
            body = response.read(_MAX_RESPONSE_BYTES + 1)
            if len(body) > _MAX_RESPONSE_BYTES:
                raise MetaAPIError("Meta returned an oversized response.")
    except HTTPError as exc:
        raise MetaAPIError(
            f"Meta Graph API returned HTTP {exc.code}.",
            status_code=exc.code,
            retry_after=exc.headers.get("Retry-After"),
        ) from exc
    except URLError as exc:
        raise MetaAPIError("Could not reach the Meta Graph API.") from exc
    except TimeoutError as exc:
        raise MetaAPIError("The Meta Graph API request timed out.") from exc

    try:
        payload = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MetaAPIError("Meta returned an invalid JSON response.") from exc

    if not isinstance(payload, dict):
        raise MetaAPIError("Meta returned an unexpected response.")
    if payload.get("error"):
        error = payload["error"]
        code = error.get("code") if isinstance(error, dict) else None
        rate_limit_codes = {4, 17, 32, 613}
        raise MetaAPIError(
            f"Meta Graph API rejected the request (error code {code or 'unknown'}).",
            status_code=429 if code in rate_limit_codes else 400,
        )
    return payload


def _normalise_hashtag(value):
    hashtag = str(value).strip().lstrip("#").lower()
    if not _HASHTAG_PATTERN.fullmatch(hashtag):
        raise MetaAPIError("A configured hashtag has an invalid format.")
    return hashtag


def _recent_hashtags(user_id, token):
    payload = graph_get(
        f"/{user_id}/recently_searched_hashtags",
        {"fields": "id,name"},
        token,
    )
    results = payload.get("data")
    if not isinstance(results, list):
        raise MetaAPIError("Meta returned an invalid recently-searched-hashtags response.")
    return results


def _resolve_hashtag(hashtag, user_id, token):
    recent = _recent_hashtags(user_id, token)
    for item in recent:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        if name and item.get("id"):
            try:
                if _normalise_hashtag(name) == hashtag:
                    return str(item["id"])
            except MetaAPIError:
                continue

    if len(recent) >= 30:
        raise MetaAPIError(
            "The connected Instagram account has reached Meta's 30-unique-hashtag limit "
            "for the rolling seven-day period.",
            status_code=429,
        )

    payload = graph_get(
        "/ig_hashtag_search",
        {"user_id": user_id, "q": hashtag},
        token,
    )
    results = payload.get("data")
    if not isinstance(results, list) or not results or not results[0].get("id"):
        raise MetaAPIError("Meta did not return an ID for the configured hashtag.")
    return str(results[0]["id"])


def is_reel_permalink(value):
    try:
        parsed = urlsplit(value)
    except (TypeError, ValueError):
        return False
    return (
        parsed.scheme == "https"
        and parsed.hostname in {"instagram.com", "www.instagram.com"}
        and not parsed.query
        and not parsed.fragment
        and bool(_REEL_PATH_PATTERN.fullmatch(parsed.path))
    )


def _published_at(value):
    if not value:
        return None
    parsed = parse_datetime(value)
    if parsed and timezone.is_naive(parsed):
        return timezone.make_aware(parsed, timezone.get_current_timezone())
    return parsed


def _reserve_oembed_request():
    now = timezone.now()
    cutoff = now - _OEMBED_WINDOW
    with transaction.atomic():
        usage, _ = MetaAPIUsage.objects.get_or_create(key="oembed")
        usage = MetaAPIUsage.objects.select_for_update().get(pk=usage.pk)
        recent_requests = []
        for value in usage.request_timestamps:
            timestamp = parse_datetime(value)
            if timestamp is None:
                raise MetaAPIError("The stored oEmbed usage counter is invalid.")
            if timezone.is_naive(timestamp):
                timestamp = timezone.make_aware(
                    timestamp,
                    timezone.get_current_timezone(),
                )
            if timestamp > cutoff:
                recent_requests.append(timestamp.isoformat())

        if len(recent_requests) >= _OEMBED_LOCAL_LIMIT:
            raise MetaAPIError(
                "The local oEmbed request budget is exhausted for this hour.",
                status_code=429,
            )

        recent_requests.append(now.isoformat())
        usage.request_timestamps = recent_requests
        usage.save(update_fields=("request_timestamps", "updated_at"))


def _store_reels(source, media, seen_media_ids):
    now = timezone.now()
    stored = 0
    for item in media:
        if not isinstance(item, dict):
            continue
        media_id = item.get("id")
        permalink = item.get("permalink")
        if (
            not media_id
            or str(media_id) in seen_media_ids
            or item.get("media_type") != "VIDEO"
            or not is_reel_permalink(permalink)
        ):
            continue

        seen_media_ids.add(str(media_id))
        reel, _ = Reel.objects.update_or_create(
            instagram_media_id=str(media_id),
            defaults={
                "permalink": permalink,
                "published_at": _published_at(item.get("timestamp")),
                "expires_at": now + _MEDIA_TTL,
            },
        )
        reel.sources.add(source)
        stored += 1
    return stored


def refresh_source(source):
    token, user_id, _ = _configured_graph_token()
    now = timezone.now()
    if source.next_refresh_at and source.next_refresh_at > now:
        return 0

    hashtag = _normalise_hashtag(source.hashtag)
    if source.hashtag != hashtag:
        source.hashtag = hashtag
    source.last_queried_at = now
    source.next_refresh_at = now + _REFRESH_INTERVAL
    source.save(update_fields=("hashtag", "last_queried_at", "next_refresh_at"))

    hashtag_id = source.hashtag_id or _resolve_hashtag(hashtag, user_id, token)
    if source.hashtag_id != hashtag_id:
        source.hashtag_id = hashtag_id
        source.save(update_fields=("hashtag_id",))

    fields = "id,media_type,permalink,timestamp"
    stored = 0
    seen_media_ids = set()
    for edge in ("top_media", "recent_media"):
        payload = graph_get(
            f"/{hashtag_id}/{edge}",
            {"user_id": user_id, "fields": fields, "limit": 50},
            token,
        )
        media = payload.get("data")
        if not isinstance(media, list):
            raise MetaAPIError(f"Meta returned invalid data for the {edge} endpoint.")
        stored += _store_reels(source, media, seen_media_ids)
    return stored


def refresh_active_sources():
    _configured_graph_token()
    now = timezone.now()
    Reel.objects.filter(expires_at__lte=now).delete()
    refreshed = 0
    stored = 0
    for source in ReelSource.objects.filter(is_active=True).order_by("hashtag"):
        if source.next_refresh_at and source.next_refresh_at > now:
            continue
        stored += refresh_source(source)
        refreshed += 1
    return refreshed, stored


def get_oembed_html(permalink):
    if not is_reel_permalink(permalink):
        raise MetaAPIError("Only official Instagram Reel permalinks can be embedded.")
    if not settings.META_APP_ID or not settings.META_APP_SECRET:
        raise MetaConfigurationError(
            "META_APP_ID and META_APP_SECRET are required for Instagram oEmbed."
        )
    if not _GRAPH_VERSION_PATTERN.fullmatch(settings.META_GRAPH_API_VERSION):
        raise MetaConfigurationError("META_GRAPH_API_VERSION has an invalid format.")

    _reserve_oembed_request()
    app_access_token = f"{settings.META_APP_ID}|{settings.META_APP_SECRET}"
    payload = graph_get(
        "/instagram_oembed",
        {
            "url": permalink,
            "omitscript": "true",
            "fields": "html,provider_name,type",
        },
        app_access_token,
    )
    html = payload.get("html")
    if (
        payload.get("provider_name") != "Instagram"
        or payload.get("type") != "rich"
        or not isinstance(html, str)
        or len(html) > 200_000
        or not html.lstrip().startswith("<blockquote")
        or "instagram-media" not in html
    ):
        raise MetaAPIError("Meta did not return a valid Instagram embed.")
    return html
