from django.core.validators import FileExtensionValidator
from django.db import models

from .validators import LogoImageField, validate_logo_upload


class LogoField(models.ImageField):
    def formfield(self, **kwargs):
        kwargs["form_class"] = LogoImageField
        return super().formfield(**kwargs)


class WebsiteSettings(models.Model):
    id = models.PositiveSmallIntegerField(
        primary_key=True,
        default=1,
        editable=False,
    )
    logo = LogoField(
        upload_to="branding/logos/",
        blank=True,
        validators=[
            FileExtensionValidator(["jpg", "jpeg", "png", "webp"]),
            validate_logo_upload,
        ],
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "website branding"
        verbose_name_plural = "website branding"

    def __str__(self):
        return "Website branding"
