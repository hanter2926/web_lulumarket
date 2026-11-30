from pathlib import Path

from django.core.exceptions import ValidationError
from django.forms import ImageField
from PIL import Image, UnidentifiedImageError


MAX_LOGO_FILE_SIZE = 2 * 1024 * 1024
MAX_LOGO_DIMENSION = 6000
ALLOWED_LOGO_FORMATS = {"JPEG", "PNG", "WEBP"}
LOGO_EXTENSION_FORMATS = {
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".png": "PNG",
    ".webp": "WEBP",
}


class LogoImageField(ImageField):
    def to_python(self, data):
        if getattr(data, "_committed", False):
            return data

        upload_size = getattr(data, "size", None)
        if upload_size is not None and upload_size > MAX_LOGO_FILE_SIZE:
            raise ValidationError("Logo files must be 2 MB or smaller.")
        return super().to_python(data)


def validate_logo_upload(upload):
    if upload.size > MAX_LOGO_FILE_SIZE:
        raise ValidationError("Logo files must be 2 MB or smaller.")

    try:
        with Image.open(upload) as image:
            image_format = image.format
            width, height = image.size
            image.verify()
    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        OSError,
        UnidentifiedImageError,
        ValueError,
    ) as error:
        raise ValidationError(
            "Upload a valid PNG, JPEG, or WebP logo image."
        ) from error
    finally:
        upload.seek(0)

    if image_format not in ALLOWED_LOGO_FORMATS:
        raise ValidationError("Logo must be a PNG, JPEG, or WebP image.")

    extension = Path(upload.name).suffix.lower()
    if LOGO_EXTENSION_FORMATS.get(extension) != image_format:
        raise ValidationError("Logo file extension must match its image format.")

    if width > MAX_LOGO_DIMENSION or height > MAX_LOGO_DIMENSION:
        raise ValidationError(
            "Logo dimensions must not exceed 6000 pixels on either side."
        )
