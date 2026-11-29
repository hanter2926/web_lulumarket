from django.contrib import admin

from .models import Reel, ReelSource


@admin.register(ReelSource)
class ReelSourceAdmin(admin.ModelAdmin):
    list_display = ("hashtag", "is_active", "last_queried_at", "next_refresh_at")
    list_filter = ("is_active",)
    search_fields = ("hashtag",)
    readonly_fields = ("hashtag_id", "last_queried_at", "next_refresh_at", "created_at")


@admin.register(Reel)
class ReelAdmin(admin.ModelAdmin):
    list_display = ("instagram_media_id", "permalink", "published_at", "expires_at")
    search_fields = ("instagram_media_id",)
    readonly_fields = (
        "instagram_media_id",
        "permalink",
        "published_at",
        "discovered_at",
        "expires_at",
        "sources",
    )

    def has_add_permission(self, request):
        return False
