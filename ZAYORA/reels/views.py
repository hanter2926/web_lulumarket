import random

from django.conf import settings
from django.core import signing
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET

from .models import Reel
from .services import MetaAPIError, MetaConfigurationError, get_oembed_html


_PAGE_SIZE = 5
_MAX_SNAPSHOT_SIZE = 200
_CURSOR_MAX_AGE_SECONDS = 60 * 60


def feed_page(request):
    return render(request, "reels/feed.html")


def _new_snapshot():
    reel_ids = list(
        Reel.objects.filter(expires_at__gt=timezone.now())
        .order_by("pk")
        .values_list("pk", flat=True)[:_MAX_SNAPSHOT_SIZE]
    )
    random.SystemRandom().shuffle(reel_ids)
    return reel_ids


def _decode_cursor(cursor):
    try:
        payload = signing.loads(
            cursor,
            salt="reels.feed.cursor",
            max_age=_CURSOR_MAX_AGE_SECONDS,
        )
    except signing.BadSignature as exc:
        raise ValueError("This feed cursor is invalid or expired.") from exc

    if not isinstance(payload, dict):
        raise ValueError("This feed cursor is invalid.")
    reel_ids = payload.get("ids")
    offset = payload.get("offset")
    if (
        not isinstance(reel_ids, list)
        or len(reel_ids) > _MAX_SNAPSHOT_SIZE
        or any(type(reel_id) is not int or reel_id < 1 for reel_id in reel_ids)
        or type(offset) is not int
        or offset < 0
        or offset > len(reel_ids)
    ):
        raise ValueError("This feed cursor is invalid.")
    return reel_ids, offset


@require_GET
def feed_api(request):
    cursor = request.GET.get("cursor")
    if cursor:
        try:
            reel_ids, offset = _decode_cursor(cursor)
        except ValueError as exc:
            return JsonResponse(
                {"error": "invalid_cursor", "detail": str(exc)},
                status=400,
            )
    else:
        reel_ids = _new_snapshot()
        offset = 0

    available = Reel.objects.filter(
        pk__in=reel_ids,
        expires_at__gt=timezone.now(),
    )
    reels_by_id = {reel.pk: reel for reel in available}
    page_ids = []
    next_offset = offset
    while next_offset < len(reel_ids) and len(page_ids) < _PAGE_SIZE:
        reel_id = reel_ids[next_offset]
        next_offset += 1
        if reel_id in reels_by_id:
            page_ids.append(reel_id)

    results = []
    for reel_id in page_ids:
        reel = reels_by_id[reel_id]
        results.append(
            {
                "id": reel.pk,
                "permalink": reel.permalink,
                "published_at": (
                    reel.published_at.isoformat() if reel.published_at else None
                ),
                "embed_url": reverse("reels_embed_api", args=(reel.pk,)),
            }
        )

    next_cursor = None
    if next_offset < len(reel_ids):
        next_cursor = signing.dumps(
            {"ids": reel_ids, "offset": next_offset},
            salt="reels.feed.cursor",
        )

    if not results and not reel_ids and (
        not settings.META_INSTAGRAM_USER_ID
        or not settings.META_INSTAGRAM_ACCESS_TOKEN
    ):
        return JsonResponse(
            {
                "error": "meta_not_configured",
                "detail": "Instagram discovery is not configured. Meta approval and server-side credentials are required.",
            },
            status=503,
        )

    return JsonResponse({"results": results, "next_cursor": next_cursor})


@require_GET
def embed_api(request, reel_id):
    reel = get_object_or_404(
        Reel,
        pk=reel_id,
        expires_at__gt=timezone.now(),
    )
    try:
        html = get_oembed_html(reel.permalink)
    except MetaConfigurationError as exc:
        return JsonResponse(
            {"error": "meta_not_configured", "detail": str(exc)},
            status=503,
        )
    except MetaAPIError as exc:
        status = 429 if exc.status_code == 429 else 502
        response = JsonResponse(
            {"error": "embed_unavailable", "detail": str(exc)},
            status=status,
        )
        if exc.retry_after:
            response["Retry-After"] = exc.retry_after
        return response
    return JsonResponse({"html": html})
