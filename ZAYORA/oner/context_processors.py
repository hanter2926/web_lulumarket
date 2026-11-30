from .models import WebsiteSettings


def website_settings(request):
    return {
        "website_settings": WebsiteSettings.objects.filter(pk=1).first(),
    }
