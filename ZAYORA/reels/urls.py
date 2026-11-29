from django.urls import path

from . import views


urlpatterns = [
    path("reels/", views.feed_page, name="reels_feed"),
    path("api/reels/feed/", views.feed_api, name="reels_feed_api"),
    path(
        "api/reels/<int:reel_id>/embed/",
        views.embed_api,
        name="reels_embed_api",
    ),
]
