from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac

from .models import PasswordLoginThrottle

PASSWORD_LOGIN_MAX_FAILURES = 5
PASSWORD_LOGIN_WINDOW = timedelta(minutes=15)


def _identity_digest(scope, value):
    return salted_hmac(
        f"accounts.password_login.{scope}",
        str(value).strip().casefold(),
        secret=settings.SECRET_KEY,
    ).hexdigest()


def _identities(email, ip_address):
    identities = [
        (
            PasswordLoginThrottle.Scope.EMAIL,
            _identity_digest(PasswordLoginThrottle.Scope.EMAIL, email),
        )
    ]
    if ip_address:
        identities.append(
            (
                PasswordLoginThrottle.Scope.IP,
                _identity_digest(PasswordLoginThrottle.Scope.IP, ip_address),
            )
        )
    return sorted(identities)


def password_login_is_throttled(email, ip_address):
    now = timezone.now()
    return any(
        PasswordLoginThrottle.objects.filter(
            scope=scope,
            identity_digest=digest,
            window_started_at__gte=now - PASSWORD_LOGIN_WINDOW,
            failure_count__gte=PASSWORD_LOGIN_MAX_FAILURES,
        ).exists()
        for scope, digest in _identities(email, ip_address)
    )


def record_failed_password_login(email, ip_address):
    now = timezone.now()
    identities = _identities(email, ip_address)

    with transaction.atomic():
        PasswordLoginThrottle.objects.filter(
            window_started_at__lt=now - PASSWORD_LOGIN_WINDOW
        ).delete()

        for scope, digest in identities:
            throttle, _ = PasswordLoginThrottle.objects.get_or_create(
                scope=scope,
                identity_digest=digest,
                defaults={"window_started_at": now},
            )
            throttle = PasswordLoginThrottle.objects.select_for_update().get(
                pk=throttle.pk
            )
            if now - throttle.window_started_at >= PASSWORD_LOGIN_WINDOW:
                throttle.window_started_at = now
                throttle.failure_count = 0

            if throttle.failure_count < PASSWORD_LOGIN_MAX_FAILURES:
                throttle.failure_count += 1
            throttle.save(update_fields=["window_started_at", "failure_count"])
