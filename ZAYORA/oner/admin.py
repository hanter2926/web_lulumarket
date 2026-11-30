from django.contrib import admin
from django.utils.html import format_html

from .models import WebsiteSettings


@admin.register(WebsiteSettings)
class WebsiteSettingsAdmin(admin.ModelAdmin):
    fields = ("logo", "logo_preview", "updated_at")
    readonly_fields = ("logo_preview", "updated_at")

    def has_add_permission(self, request):
        return (
            not WebsiteSettings.objects.exists()
            and super().has_add_permission(request)
        )

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="Current logo preview")
    def logo_preview(self, obj):
        if obj is None or not obj.logo:
            return "No logo uploaded."
        return format_html(
            '<img src="{}" alt="Current website logo" width="220">',
            obj.logo.url,
        )
