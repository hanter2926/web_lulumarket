from datetime import timedelta

from django.contrib.auth.models import AbstractUser
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


class CustomUser(AbstractUser):
    class AccountStatus(models.TextChoices):
        PENDING_VERIFICATION = "pending_verification", "Pending verification"
        ACTIVE = "active", "Active"
        ADMIN_DISABLED = "admin_disabled", "Disabled by administrator"

    email = models.EmailField(unique=True)
    account_status = models.CharField(
        max_length=24,
        choices=AccountStatus.choices,
        default=AccountStatus.ACTIVE,
    )
    is_email_verified = models.BooleanField(default=False)
    phone = models.CharField(max_length=20, blank=True, null=True)
    avatar = models.ImageField(upload_to="profiles/", blank=True, null=True)
    is_vendor = models.BooleanField(default=False)
    is_customer = models.BooleanField(default=True)
    is_owner = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["username"]

    def __str__(self):
        return self.email or self.username

    def can_change_password(self):
        from sellers.models import SellerPasswordChangeEvent

        all_events = SellerPasswordChangeEvent.objects.filter(
            user=self,
            event_type="manual_change",
        ).order_by("changed_at")

        recent_events = all_events.filter(changed_at__gte=timezone.now() - timedelta(days=30))

        if recent_events.count() < 3:
            next_available = all_events[0].changed_at + timedelta(days=30) if all_events.exists() else None
            return True, next_available

        oldest_recent = recent_events[0]
        next_available = oldest_recent.changed_at + timedelta(days=30)
        return False, next_available

    def change_password(self, current_password, new_password):
        from sellers.models import SellerPasswordChangeEvent

        allowed, next_available = self.can_change_password()
        if not allowed:
            if next_available:
                return False, f"You have reached the maximum password change limit of 3 password changes within 30 days. Next change available on {next_available.strftime('%Y-%m-%d')}."
            return False, "You have reached the maximum password change limit of 3 password changes within 30 days."

        try:
            validate_password(new_password, self)
        except ValidationError as exc:
            return False, exc.messages[0]

        self.set_password(new_password)
        self.save(update_fields=["password", "updated_at"])
        SellerPasswordChangeEvent.objects.create(user=self, event_type="manual_change")
        return True, "success"


class UserProfile(models.Model):
    user = models.OneToOneField(CustomUser, on_delete=models.CASCADE, related_name="profile")
    full_name = models.CharField(max_length=150, blank=True)
    phone = models.CharField(max_length=20, blank=True, null=True)
    avatar = models.ImageField(upload_to="profiles/", blank=True, null=True)
    delivery_location = models.CharField(max_length=200, blank=True, null=True)
    address = models.TextField(blank=True, null=True)
    city = models.CharField(max_length=100, blank=True, null=True)
    state = models.CharField(max_length=100, blank=True, null=True)
    country = models.CharField(max_length=100, blank=True, null=True)
    pincode = models.CharField(max_length=20, blank=True, null=True)
    pending_phone = models.CharField(max_length=20, blank=True, null=True)
    pending_phone_otp = models.CharField(max_length=6, blank=True, null=True)
    pending_phone_otp_expires_at = models.DateTimeField(blank=True, null=True)
    pending_phone_otp_attempts = models.PositiveSmallIntegerField(default=0)
    otp = models.CharField(max_length=6, blank=True, null=True)
    otp_expires_at = models.DateTimeField(blank=True, null=True)
    otp_attempts = models.PositiveSmallIntegerField(default=0)
    otp_request_count = models.PositiveSmallIntegerField(default=0)
    otp_request_window_started_at = models.DateTimeField(blank=True, null=True)
    is_phone_verified = models.BooleanField(default=False)
    last_otp_sent_at = models.DateTimeField(blank=True, null=True)
    # Notification preferences
    notif_order_updates = models.BooleanField(default=True)
    notif_promotions = models.BooleanField(default=False)
    notif_important = models.BooleanField(default=True)
    # Language and appearance preferences
    language = models.CharField(max_length=10, blank=True, default='en')
    appearance = models.CharField(max_length=20, blank=True, default='system')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.full_name or self.user.email


class EmailOTPChallenge(models.Model):
    class Purpose(models.TextChoices):
        SIGNUP = "signup", "Signup verification"
        PASSWORD_RESET = "password_reset", "Password reset"
        LOGIN = "login", "Login"

    user = models.ForeignKey(
        CustomUser,
        on_delete=models.CASCADE,
        related_name="email_otp_challenges",
        null=True,
        blank=True,
    )
    purpose = models.CharField(max_length=20, choices=Purpose.choices)
    email_digest = models.CharField(max_length=64)
    code_hash = models.CharField(max_length=128, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    consumed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(
                fields=["email_digest", "purpose", "-created_at"],
                name="accounts_email_otp_lookup",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["email_digest", "purpose"],
                name="accounts_email_otp_unique",
            ),
        ]


class PendingSignup(models.Model):
    email = models.EmailField(unique=True)
    username = models.CharField(max_length=150)
    password_hash = models.CharField(max_length=256)
    phone = models.CharField(max_length=20)
    first_name = models.CharField(max_length=150, blank=True)
    last_name = models.CharField(max_length=150, blank=True)
    full_name = models.CharField(max_length=150, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.email


class EmailOTPThrottle(models.Model):
    class Purpose(models.TextChoices):
        SIGNUP = "signup", "Signup verification"
        PASSWORD_RESET = "password_reset", "Password reset"
        LOGIN = "login", "Login"

    email_digest = models.CharField(max_length=64)
    purpose = models.CharField(max_length=20, choices=Purpose.choices)
    window_started_at = models.DateTimeField(default=timezone.now)
    request_count = models.PositiveSmallIntegerField(default=0)
    last_requested_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["email_digest", "purpose"],
                name="accounts_email_otp_throttle_unique",
            ),
        ]


class PasswordLoginThrottle(models.Model):
    class Scope(models.TextChoices):
        EMAIL = "email", "Email"
        IP = "ip", "IP address"

    scope = models.CharField(max_length=5, choices=Scope.choices)
    identity_digest = models.CharField(max_length=64)
    window_started_at = models.DateTimeField(default=timezone.now, db_index=True)
    failure_count = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["scope", "identity_digest"],
                name="accounts_password_login_scope_digest",
            ),
        ]


class Address(models.Model):
    LABEL_CHOICES = (
        ("Home", "Home"),
        ("Office", "Office"),
        ("Other", "Other"),
    )

    user = models.ForeignKey(CustomUser, on_delete=models.CASCADE, related_name="addresses")
    profile = models.ForeignKey(UserProfile, on_delete=models.CASCADE, related_name="addresses", null=True, blank=True)
    label = models.CharField(max_length=50, default="Home")
    full_name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20)
    address_line_1 = models.CharField(max_length=255)
    address_line_2 = models.CharField(max_length=255, blank=True, null=True)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=100)
    country = models.CharField(max_length=100, default="India")
    pincode = models.CharField(max_length=20)
    landmark = models.CharField(max_length=200, blank=True, null=True)
    latitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        blank=True,
        null=True,
        validators=[MinValueValidator(-90), MaxValueValidator(90)],
    )
    longitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        blank=True,
        null=True,
        validators=[MinValueValidator(-180), MaxValueValidator(180)],
    )
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_default", "-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(latitude__isnull=True)
                | models.Q(latitude__gte=-90, latitude__lte=90),
                name="address_latitude_range",
            ),
            models.CheckConstraint(
                condition=models.Q(longitude__isnull=True)
                | models.Q(longitude__gte=-180, longitude__lte=180),
                name="address_longitude_range",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(latitude__isnull=True, longitude__isnull=True)
                    | models.Q(latitude__isnull=False, longitude__isnull=False)
                ),
                name="address_coordinates_paired",
            ),
        ]

    def clean(self):
        super().clean()
        if (self.latitude is None) != (self.longitude is None):
            raise ValidationError({
                "latitude": "Enter both coordinates, or leave both blank.",
                "longitude": "Enter both coordinates, or leave both blank.",
            })

    def __str__(self):
        return f"{self.label}: {self.city}"


class PaymentMethod(models.Model):
    user = models.ForeignKey(CustomUser, on_delete=models.CASCADE, related_name="payment_methods")
    card_holder_name = models.CharField(max_length=150)
    card_last4 = models.CharField(max_length=4)
    card_brand = models.CharField(max_length=50, default="Visa")
    expiry_month = models.CharField(max_length=2)
    expiry_year = models.CharField(max_length=4)
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_default", "-created_at"]

    def __str__(self):
        return f"{self.card_brand} ending {self.card_last4}"


class HomeSlider(models.Model):
    title = models.CharField(max_length=140, blank=True)
    subtitle = models.CharField(max_length=255, blank=True)
    image = models.ImageField(upload_to='sliders/', help_text='Desktop/banner image')
    mobile_image = models.ImageField(upload_to='sliders/mobile/', null=True, blank=True, help_text='Optional mobile image')
    button_text = models.CharField(max_length=64, blank=True)
    button_link = models.CharField(max_length=1024, blank=True, help_text='Destination URL (internal or external)')
    display_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['display_order', '-created_at']

    def clean(self):
        # Enforce maximum 8 active sliders
        if self.is_active:
            qs = HomeSlider.objects.filter(is_active=True)
            if self.pk:
                qs = qs.exclude(pk=self.pk)
            if qs.count() >= 8:
                raise ValidationError('Cannot have more than 8 active sliders.')

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.title or 'Slider'} ({'Active' if self.is_active else 'Inactive'})"
