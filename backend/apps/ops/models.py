"""MoveGo operations layer (2026-12-20 upgrade).

Everything around the trip that makes the platform operable: driver money,
ratings, in-trip chat, safety, cancellation rules, notifications/push,
support, tariffs/receipts, scheduled rides and the admin/ops console.

Money is always integer kobo, server-owned. Never trust browser amounts.
"""
import secrets

from django.conf import settings
from django.db import models
from django.utils import timezone


class PlatformConfig(models.Model):
    """Singleton operator settings. Edit via admin console, not code."""

    commission_bps = models.PositiveIntegerField(default=1500)  # 15.00%
    cancellation_fee_bps = models.PositiveIntegerField(default=2000)  # 20% of fare
    cancellation_fee_cap_kobo = models.PositiveBigIntegerField(default=100_000)  # ₦1,000
    cancellation_free_window_s = models.PositiveIntegerField(default=120)
    no_show_wait_s = models.PositiveIntegerField(default=300)
    no_show_fee_kobo = models.PositiveBigIntegerField(default=50_000)  # ₦500
    scheduled_cancel_free_hours = models.PositiveIntegerField(default=2)
    min_payout_kobo = models.PositiveBigIntegerField(default=100_000)  # ₦1,000
    updated_at = models.DateTimeField(auto_now=True)

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class Tariff(models.Model):
    """Operator-approved fare tariff per category (replaces illustrative dict)."""

    category = models.CharField(max_length=30, unique=True)
    base_kobo = models.PositiveBigIntegerField()
    per_km_kobo = models.PositiveBigIntegerField()
    per_min_kobo = models.PositiveBigIntegerField()
    minimum_kobo = models.PositiveBigIntegerField()
    is_active = models.BooleanField(default=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    def quote_kobo(self, distance_m, duration_s):
        fare = (self.base_kobo
                + self.per_km_kobo * int(distance_m) // 1000
                + self.per_min_kobo * int(duration_s) // 60)
        return max(fare, self.minimum_kobo)


class DriverWallet(models.Model):
    driver = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="driver_wallet")
    # May go negative: cash-trip commission owed to MoveGo is debt.
    balance_kobo = models.BigIntegerField(default=0)
    bank_name = models.CharField(max_length=80, blank=True)
    bank_account_number = models.CharField(max_length=20, blank=True)
    bank_account_name = models.CharField(max_length=120, blank=True)
    updated_at = models.DateTimeField(auto_now=True)


class LedgerEntry(models.Model):
    class Kind(models.TextChoices):
        TRIP_EARNING = "trip_earning", "Trip earning (online payment)"
        COMMISSION_DEBT = "commission_debt", "Commission owed (cash trip)"
        PAYOUT = "payout", "Payout to bank"
        PAYOUT_REVERSAL = "payout_reversal", "Payout reversed"
        CANCELLATION_FEE = "cancellation_fee", "Cancellation fee share"
        ADJUSTMENT = "adjustment", "Manual adjustment"

    wallet = models.ForeignKey(DriverWallet, on_delete=models.PROTECT, related_name="entries")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    amount_kobo = models.BigIntegerField()  # signed; + credit, - debit
    balance_after_kobo = models.BigIntegerField()
    ride = models.ForeignKey("rides.Ride", null=True, blank=True,
                             on_delete=models.SET_NULL, related_name="+")
    note = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at", "-id")


class Settlement(models.Model):
    """One idempotent money settlement per completed ride."""

    ride = models.OneToOneField("rides.Ride", on_delete=models.PROTECT, related_name="settlement")
    fare_kobo = models.PositiveBigIntegerField()
    commission_kobo = models.PositiveBigIntegerField()
    driver_net_kobo = models.BigIntegerField()
    method = models.CharField(max_length=12)  # cash | paystack
    created_at = models.DateTimeField(auto_now_add=True)


class PayoutRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved / paid"
        REJECTED = "rejected", "Rejected"

    wallet = models.ForeignKey(DriverWallet, on_delete=models.PROTECT, related_name="payouts")
    amount_kobo = models.PositiveBigIntegerField()
    bank_name = models.CharField(max_length=80)
    bank_account_number = models.CharField(max_length=20)
    bank_account_name = models.CharField(max_length=120)
    status = models.CharField(max_length=10, choices=Status.choices,
                              default=Status.PENDING, db_index=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name="+")
    review_note = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)


class Rating(models.Model):
    ride = models.ForeignKey("rides.Ride", on_delete=models.CASCADE, related_name="ratings")
    rater = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ratings_given")
    ratee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="ratings_received")
    stars = models.PositiveSmallIntegerField()  # 1..5, validated in API + constraint
    tags = models.JSONField(default=list, blank=True)
    comment = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["ride", "rater"], name="ops_one_rating_per_ride_rater"),
            models.CheckConstraint(condition=models.Q(stars__gte=1, stars__lte=5),
                                   name="ops_rating_stars_1_5"),
        ]


class ChatMessage(models.Model):
    ride = models.ForeignKey("rides.Ride", on_delete=models.CASCADE, related_name="chat_messages")
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    body = models.CharField(max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("created_at", "id")


class PickupPin(models.Model):
    ride = models.OneToOneField("rides.Ride", on_delete=models.CASCADE, related_name="pickup_pin")
    pin = models.CharField(max_length=4)
    attempts = models.PositiveSmallIntegerField(default=0)
    verified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    @classmethod
    def for_ride(cls, ride):
        obj, _ = cls.objects.get_or_create(
            ride=ride, defaults={"pin": f"{secrets.randbelow(10000):04d}"})
        return obj


def _share_token():
    return secrets.token_urlsafe(32)


class TripShare(models.Model):
    ride = models.ForeignKey("rides.Ride", on_delete=models.CASCADE, related_name="shares")
    token = models.CharField(max_length=43, unique=True, db_index=True,
                             default=_share_token)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def is_live(self):
        return self.revoked_at is None and self.expires_at > timezone.now()


class SosAlert(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        RESOLVED = "resolved", "Resolved"

    ride = models.ForeignKey("rides.Ride", null=True, blank=True,
                             on_delete=models.SET_NULL, related_name="sos_alerts")
    raised_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    note = models.CharField(max_length=500, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices,
                              default=Status.OPEN, db_index=True)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name="+")
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class CancellationRecord(models.Model):
    ride = models.ForeignKey("rides.Ride", on_delete=models.CASCADE, related_name="cancellations")
    cancelled_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    by_role = models.CharField(max_length=10)  # passenger | driver
    reason = models.CharField(max_length=255, blank=True)
    fee_kobo = models.PositiveBigIntegerField(default=0)
    no_show = models.BooleanField(default=False)
    ride_returned_to_search = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)


class Notification(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="movego_notifications")
    kind = models.CharField(max_length=30, default="info")
    title = models.CharField(max_length=160)
    body = models.CharField(max_length=500, blank=True)
    ride = models.ForeignKey("rides.Ride", null=True, blank=True,
                             on_delete=models.SET_NULL, related_name="+")
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at", "-id")


class DeviceToken(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="device_tokens")
    token = models.CharField(max_length=512, unique=True)
    platform = models.CharField(max_length=20, default="android")
    created_at = models.DateTimeField(auto_now_add=True)
    last_seen_at = models.DateTimeField(auto_now=True)


class SupportTicket(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        ANSWERED = "answered", "Answered"
        CLOSED = "closed", "Closed"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="support_tickets")
    ride = models.ForeignKey("rides.Ride", null=True, blank=True,
                             on_delete=models.SET_NULL, related_name="support_tickets")
    category = models.CharField(max_length=60)
    subject = models.CharField(max_length=160)
    details = models.TextField(max_length=4000)
    status = models.CharField(max_length=10, choices=Status.choices,
                              default=Status.OPEN, db_index=True)
    admin_reply = models.TextField(max_length=4000, blank=True)
    replied_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class ScheduledRide(models.Model):
    """Book ahead (e.g. tomorrow 04:00 Africa/Lagos). Activates into a Ride."""

    class Status(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        DRIVER_CLAIMED = "driver_claimed", "Driver claimed"
        ACTIVATED = "activated", "Activated"
        CANCELLED = "cancelled", "Cancelled"
        EXPIRED = "expired", "Expired (no driver)"

    class FareMode(models.TextChoices):
        FIXED = "fixed", "Fixed fare (locked estimate)"
        BIDDING = "bidding", "Offer your price at activation"

    passenger = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                  related_name="scheduled_rides")
    driver = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                               on_delete=models.PROTECT, related_name="claimed_scheduled_rides")
    ride = models.OneToOneField("rides.Ride", null=True, blank=True,
                                on_delete=models.SET_NULL, related_name="scheduled_source")
    pickup_label = models.CharField(max_length=255)
    destination_label = models.CharField(max_length=255)
    pickup_latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    pickup_longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    destination_latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    destination_longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    category = models.CharField(max_length=30)
    scheduled_for = models.DateTimeField(db_index=True)  # stored UTC, shown Africa/Lagos
    fare_mode = models.CharField(max_length=10, choices=FareMode.choices, default=FareMode.FIXED)
    estimated_fare_kobo = models.PositiveBigIntegerField(null=True, blank=True)
    passenger_offer_kobo = models.PositiveBigIntegerField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices,
                              default=Status.SCHEDULED, db_index=True)
    reminder_60_sent_at = models.DateTimeField(null=True, blank=True)
    reminder_15_sent_at = models.DateTimeField(null=True, blank=True)
    cancel_fee_kobo = models.PositiveBigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("scheduled_for", "id")
