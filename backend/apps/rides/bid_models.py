"""inDrive-style bidding: driver counter-offers on a passenger-priced ride."""
from django.conf import settings
from django.db import models
from django.db.models import Q


class RideBid(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        ACCEPTED = 'accepted', 'Accepted'
        DECLINED = 'declined', 'Declined by passenger'
        EXPIRED = 'expired', 'Expired'
        CANCELLED = 'cancelled', 'Cancelled'
        WITHDRAWN = 'withdrawn', 'Withdrawn by driver'
        PASSED = 'passed', 'Driver passed'

    ride = models.ForeignKey('rides.Ride', related_name='bids', on_delete=models.CASCADE)
    driver = models.ForeignKey(settings.AUTH_USER_MODEL, related_name='ride_bids', on_delete=models.PROTECT)
    # Server-validated counter price. Passenger price lives on Ride.passenger_offer_kobo.
    amount_kobo = models.PositiveBigIntegerField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING, db_index=True)
    distance_m = models.PositiveIntegerField(null=True, blank=True)
    eta_min = models.PositiveSmallIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(db_index=True)
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ('amount_kobo', 'created_at', 'id')
        constraints = [
            models.UniqueConstraint(fields=['ride', 'driver'], condition=Q(status='pending'),
                                    name='movego_one_pending_bid_per_driver'),
            models.CheckConstraint(condition=Q(amount_kobo__gt=0), name='movego_bid_amount_positive'),
        ]
