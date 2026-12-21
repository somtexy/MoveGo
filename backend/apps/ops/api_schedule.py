"""Scheduled rides: book ahead, driver claim board, activation into a Ride.

Suggested routes (integrator wires config/urls):
    POST /api/ops/scheduled/                 schedule_create
    GET  /api/ops/scheduled/mine/            schedule_list_mine
    POST /api/ops/scheduled/<id>/cancel/     schedule_cancel
    POST /api/ops/scheduled/<id>/reschedule/ schedule_reschedule
    GET  /api/ops/scheduled/board/           driver_board
    POST /api/ops/scheduled/<id>/claim/      schedule_claim
    POST /api/ops/scheduled/<id>/unclaim/    schedule_unclaim
    POST /api/ops/scheduled/<id>/activate/   schedule_activate (staff/system)

Views take scheduled_id as a kwarg; a JSON body {"scheduled_id": ...} is
also accepted so either URL style works.

Times: scheduled_for is ISO 8601. A naive value is read as Africa/Lagos
wall time (e.g. "2026-12-21T04:00:00" = 04:00 Lagos); stored UTC.
Money is integer kobo, server-owned; client fare amounts are never stored
except a validated bidding offer.
"""
import math
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils import timezone
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_POST

from apps.drivers.models import DriverProfile
from apps.rides.models import Ride

from .api_inbox import active_tariff, valid_distance_duration
from .helpers import body, fail, is_driver, iso, naira, notify, ok, require_staff, require_user
from .models import PickupPin, PlatformConfig, ScheduledRide

LAGOS = ZoneInfo("Africa/Lagos")
MIN_LEAD = timedelta(minutes=15)
MAX_LEAD = timedelta(days=30)
BOARD_WINDOW = timedelta(days=7)
ACTIVATE_LEAD = timedelta(minutes=10)   # activate up to 10 min early
BIDDING_WINDOW = timedelta(minutes=10)
UNCLAIM_MIN_LEAD = timedelta(hours=2)
EXPIRE_AFTER = timedelta(minutes=30)    # unclaimed + this far past = expired
BID_FLOOR_RATIO_NUM, BID_FLOOR_RATIO_DEN = 60, 100  # offer >= 60% of estimate
MAX_OFFER_KOBO = 100_000_000            # ₦1,000,000 sanity cap


def parse_scheduled_for(value):
    """ISO string -> aware datetime; naive means Africa/Lagos. None if bad."""
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if timezone.is_naive(parsed):
        parsed = parsed.replace(tzinfo=LAGOS)
    return parsed


def validate_window(when, now=None):
    """Return an error message, or None when the time is bookable."""
    now = now or timezone.now()
    if when < now + MIN_LEAD:
        return "Scheduled time must be at least 15 minutes from now."
    if when > now + MAX_LEAD:
        return "Scheduled time must be within the next 30 days."
    return None


def _coord(value, low, high):
    """Optional coordinate -> Decimal(6dp), None when absent, False if bad."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if not math.isfinite(value) or not (low <= value <= high):
        return False
    return Decimal(str(value)).quantize(Decimal("0.000001"))


def fee_status(scheduled):
    """Derived: the model stores cancel_fee_kobo only (no fee_status field)."""
    if scheduled.status == ScheduledRide.Status.CANCELLED and scheduled.cancel_fee_kobo > 0:
        return "recorded_pending_collection"
    return "none"


def serialize(scheduled, for_driver_board=False):
    data = {
        "id": scheduled.pk,
        "status": scheduled.status,
        "fare_mode": scheduled.fare_mode,
        "category": scheduled.category,
        "pickup_label": scheduled.pickup_label,
        "destination_label": scheduled.destination_label,
        "pickup_latitude": (str(scheduled.pickup_latitude)
                            if scheduled.pickup_latitude is not None else None),
        "pickup_longitude": (str(scheduled.pickup_longitude)
                             if scheduled.pickup_longitude is not None else None),
        "destination_latitude": (str(scheduled.destination_latitude)
                                 if scheduled.destination_latitude is not None else None),
        "destination_longitude": (str(scheduled.destination_longitude)
                                  if scheduled.destination_longitude is not None else None),
        "scheduled_for": iso(scheduled.scheduled_for),
        "scheduled_for_utc": scheduled.scheduled_for.astimezone(
            ZoneInfo("UTC")).isoformat(),
        "estimated_fare_kobo": scheduled.estimated_fare_kobo,
        "estimated_fare_naira": naira(scheduled.estimated_fare_kobo),
        "passenger_offer_kobo": scheduled.passenger_offer_kobo,
        "passenger_offer_naira": naira(scheduled.passenger_offer_kobo),
        "has_driver": scheduled.driver_id is not None,
        "ride_id": scheduled.ride_id,
        "cancel_fee_kobo": scheduled.cancel_fee_kobo,
        "fee_status": fee_status(scheduled),
        "created_at": iso(scheduled.created_at),
    }
    if not for_driver_board:
        # Board rows never carry passenger identity/contact details.
        data["passenger_id"] = scheduled.passenger_id
        data["driver_id"] = scheduled.driver_id
    return data


def _approved_driver(user):
    return is_driver(user) and DriverProfile.objects.filter(
        user=user, review_status=DriverProfile.Review.APPROVED).exists()


def _scheduled_id(request, data, scheduled_id):
    if scheduled_id is not None:
        return scheduled_id
    value = (data or {}).get("scheduled_id", (data or {}).get("id"))
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _when_text(scheduled):
    return scheduled.scheduled_for.astimezone(LAGOS).strftime("%a %d %b, %I:%M %p")


@require_POST
@csrf_protect
def schedule_create(request):
    err = require_user(request)
    if err:
        return err
    data = body(request)
    if data is None:
        return fail("Expected a small JSON request.")
    pickup = data.get("pickup_label")
    destination = data.get("destination_label")
    if not isinstance(pickup, str) or not pickup.strip() or len(pickup) > 255:
        return fail("pickup_label is required.")
    if not isinstance(destination, str) or not destination.strip() \
            or len(destination) > 255:
        return fail("destination_label is required.")
    coords = {
        "pickup_latitude": _coord(data.get("pickup_latitude"), -90, 90),
        "pickup_longitude": _coord(data.get("pickup_longitude"), -180, 180),
        "destination_latitude": _coord(data.get("destination_latitude"), -90, 90),
        "destination_longitude": _coord(data.get("destination_longitude"), -180, 180),
    }
    if any(v is False for v in coords.values()):
        return fail("Coordinates are out of range.")
    tariff = active_tariff(data.get("category"))
    if tariff is None:
        return fail("Unknown or inactive category.", 422)
    when = parse_scheduled_for(data.get("scheduled_for"))
    if when is None:
        return fail("scheduled_for must be an ISO 8601 datetime.")
    problem = validate_window(when)
    if problem:
        return fail(problem, 422)
    fare_mode = data.get("fare_mode", ScheduledRide.FareMode.FIXED)
    if fare_mode not in (ScheduledRide.FareMode.FIXED, ScheduledRide.FareMode.BIDDING):
        return fail("fare_mode must be fixed or bidding.")
    distance, duration = valid_distance_duration(data)
    if distance is False:
        return fail("distance_m and duration_s must be sent together and in range.")
    estimate = tariff.quote_kobo(distance, duration) if distance else None
    offer = None
    if fare_mode == ScheduledRide.FareMode.BIDDING:
        offer = data.get("passenger_offer_kobo")
        if not isinstance(offer, int) or isinstance(offer, bool) \
                or not (0 < offer <= MAX_OFFER_KOBO):
            return fail("passenger_offer_kobo is required for bidding rides.", 422)
        if estimate is not None:
            floor = -(-estimate * BID_FLOOR_RATIO_NUM // BID_FLOOR_RATIO_DEN)
            if offer < floor:
                return ok({
                    "error": "Offer is below the minimum for this trip.",
                    "floor_kobo": floor,
                    "estimated_fare_kobo": estimate,
                }, status=422)
    scheduled = ScheduledRide.objects.create(
        passenger=request.user,
        pickup_label=pickup.strip(),
        destination_label=destination.strip(),
        category=tariff.category,
        scheduled_for=when,
        fare_mode=fare_mode,
        estimated_fare_kobo=estimate,
        passenger_offer_kobo=offer,
        **coords,
    )
    notify(request.user.pk, "scheduled_ride", "Ride scheduled",
           f"{scheduled.pickup_label} to {scheduled.destination_label} "
           f"on {_when_text(scheduled)} (Africa/Lagos).")
    return ok({"scheduled_ride": serialize(scheduled)}, status=201)


@require_GET
def schedule_list_mine(request):
    err = require_user(request)
    if err:
        return err
    mine = ScheduledRide.objects.filter(passenger=request.user)
    status = request.GET.get("status")
    if status:
        if status not in ScheduledRide.Status.values:
            return fail("Unknown status filter.")
        mine = mine.filter(status=status)
    rows = mine.order_by("scheduled_for", "id")[:100]
    return ok({"scheduled_rides": [serialize(s) for s in rows]})


def _own_scheduled(request, scheduled_id):
    return ScheduledRide.objects.filter(
        pk=scheduled_id, passenger=request.user).first()


@require_POST
@csrf_protect
def schedule_cancel(request, scheduled_id=None):
    err = require_user(request)
    if err:
        return err
    data = body(request) or {}
    scheduled = _own_scheduled(request, _scheduled_id(request, data, scheduled_id))
    if scheduled is None:
        return fail("Scheduled ride not found.", 404)
    if scheduled.status not in (ScheduledRide.Status.SCHEDULED,
                                ScheduledRide.Status.DRIVER_CLAIMED):
        return fail("This scheduled ride can no longer be cancelled.", 409)
    config = PlatformConfig.load()
    now = timezone.now()
    free = scheduled.scheduled_for - now > timedelta(
        hours=config.scheduled_cancel_free_hours)
    fee = 0
    if not free:
        basis = scheduled.estimated_fare_kobo or scheduled.passenger_offer_kobo or 0
        fee = min(config.cancellation_fee_cap_kobo,
                  basis * config.cancellation_fee_bps // 10_000)
    driver_id = scheduled.driver_id
    scheduled.status = ScheduledRide.Status.CANCELLED
    scheduled.cancel_fee_kobo = fee
    scheduled.save(update_fields=["status", "cancel_fee_kobo", "updated_at"])
    if driver_id:
        notify(driver_id, "scheduled_ride", "Scheduled ride cancelled",
               f"The {_when_text(scheduled)} trip from "
               f"{scheduled.pickup_label} was cancelled by the passenger.")
    notify(request.user.pk, "scheduled_ride", "Scheduled ride cancelled",
           "No cancellation fee." if fee == 0 else
           f"A cancellation fee of ₦{fee / 100:,.2f} was recorded and is "
           "pending collection.")
    result = serialize(scheduled)
    result["free_cancellation"] = fee == 0
    return ok({"scheduled_ride": result})


@require_POST
@csrf_protect
def schedule_reschedule(request, scheduled_id=None):
    err = require_user(request)
    if err:
        return err
    data = body(request)
    if data is None:
        return fail("Expected a small JSON request.")
    scheduled = _own_scheduled(request, _scheduled_id(request, data, scheduled_id))
    if scheduled is None:
        return fail("Scheduled ride not found.", 404)
    if scheduled.status not in (ScheduledRide.Status.SCHEDULED,
                                ScheduledRide.Status.DRIVER_CLAIMED):
        return fail("This scheduled ride can no longer be rescheduled.", 409)
    when = parse_scheduled_for(data.get("scheduled_for"))
    if when is None:
        return fail("scheduled_for must be an ISO 8601 datetime.")
    problem = validate_window(when)
    if problem:
        return fail(problem, 422)
    scheduled.scheduled_for = when
    # New time gets fresh reminders.
    scheduled.reminder_60_sent_at = None
    scheduled.reminder_15_sent_at = None
    scheduled.save(update_fields=[
        "scheduled_for", "reminder_60_sent_at", "reminder_15_sent_at", "updated_at"])
    if scheduled.driver_id:
        notify(scheduled.driver_id, "scheduled_ride", "Scheduled ride moved",
               f"Your claimed trip from {scheduled.pickup_label} moved to "
               f"{_when_text(scheduled)} (Africa/Lagos).")
    notify(request.user.pk, "scheduled_ride", "Ride rescheduled",
           f"New time: {_when_text(scheduled)} (Africa/Lagos).")
    return ok({"scheduled_ride": serialize(scheduled)})


@require_GET
def driver_board(request):
    err = require_user(request)
    if err:
        return err
    if not _approved_driver(request.user):
        return fail("Approved driver account required.", 403)
    now = timezone.now()
    rows = ScheduledRide.objects.filter(
        status=ScheduledRide.Status.SCHEDULED, driver__isnull=True,
        scheduled_for__gt=now, scheduled_for__lte=now + BOARD_WINDOW,
    ).exclude(passenger=request.user).order_by("scheduled_for", "id")[:50]
    return ok({"scheduled_rides": [serialize(s, for_driver_board=True) for s in rows]})


@require_POST
@csrf_protect
def schedule_claim(request, scheduled_id=None):
    err = require_user(request)
    if err:
        return err
    if not _approved_driver(request.user):
        return fail("Approved driver account required.", 403)
    data = body(request) or {}
    target_id = _scheduled_id(request, data, scheduled_id)
    scheduled = ScheduledRide.objects.filter(pk=target_id).first()
    if scheduled is None:
        return fail("Scheduled ride not found.", 404)
    if scheduled.passenger_id == request.user.pk:
        return fail("You cannot claim your own scheduled ride.", 403)
    # Atomic claim: only one driver can win this conditional update.
    claimed = ScheduledRide.objects.filter(
        pk=target_id, status=ScheduledRide.Status.SCHEDULED, driver__isnull=True,
        scheduled_for__gt=timezone.now(),
    ).exclude(passenger=request.user).update(
        driver=request.user, status=ScheduledRide.Status.DRIVER_CLAIMED)
    if not claimed:
        return fail("This scheduled ride is no longer available to claim.", 409)
    scheduled.refresh_from_db()
    notify(scheduled.passenger_id, "scheduled_ride", "Driver confirmed",
           f"A driver claimed your {_when_text(scheduled)} trip from "
           f"{scheduled.pickup_label}.")
    return ok({"scheduled_ride": serialize(scheduled)})


@require_POST
@csrf_protect
def schedule_unclaim(request, scheduled_id=None):
    err = require_user(request)
    if err:
        return err
    data = body(request) or {}
    target_id = _scheduled_id(request, data, scheduled_id)
    scheduled = ScheduledRide.objects.filter(
        pk=target_id, driver=request.user,
        status=ScheduledRide.Status.DRIVER_CLAIMED).first()
    if scheduled is None:
        return fail("Claimed scheduled ride not found.", 404)
    if scheduled.scheduled_for - timezone.now() <= UNCLAIM_MIN_LEAD:
        return fail("Too close to pickup to release this ride; "
                    "contact support instead.", 409)
    released = ScheduledRide.objects.filter(
        pk=target_id, driver=request.user,
        status=ScheduledRide.Status.DRIVER_CLAIMED).update(
        driver=None, status=ScheduledRide.Status.SCHEDULED)
    if not released:
        return fail("This scheduled ride changed; refresh and try again.", 409)
    scheduled.refresh_from_db()
    notify(scheduled.passenger_id, "scheduled_ride", "Driver released your ride",
           f"Your {_when_text(scheduled)} trip is back on the driver board; "
           "we will confirm a new driver.")
    return ok({"scheduled_ride": serialize(scheduled)})


def activate_due(scheduled, now=None):
    """Turn one due ScheduledRide into a live Ride. Idempotent.

    Returns the Ride, or None when the scheduled ride is in a state that
    cannot activate (cancelled/expired). Already-activated returns its Ride.
    Caller decides due-ness (endpoint/command enforce the time window).
    """
    now = now or timezone.now()
    with transaction.atomic():
        locked = ScheduledRide.objects.select_for_update().get(pk=scheduled.pk)
        if locked.ride_id:
            return locked.ride
        if locked.status not in (ScheduledRide.Status.SCHEDULED,
                                 ScheduledRide.Status.DRIVER_CLAIMED):
            return None
        ride_kwargs = dict(
            passenger_id=locked.passenger_id,
            pickup_label=locked.pickup_label,
            destination_label=locked.destination_label,
            pickup_latitude=locked.pickup_latitude,
            pickup_longitude=locked.pickup_longitude,
            destination_latitude=locked.destination_latitude,
            destination_longitude=locked.destination_longitude,
            category=locked.category,
            estimated_fare_kobo=locked.estimated_fare_kobo,
        )
        if locked.driver_id:
            ride_kwargs.update(driver_id=locked.driver_id,
                               status=Ride.Status.ASSIGNED)
            if locked.fare_mode == ScheduledRide.FareMode.BIDDING \
                    and locked.passenger_offer_kobo:
                # Driver claimed knowing the offer: that price is agreed.
                ride_kwargs.update(
                    passenger_offer_kobo=locked.passenger_offer_kobo,
                    agreed_fare_kobo=locked.passenger_offer_kobo,
                    bidding_status=Ride.Bidding.CLOSED,
                    agreed_at=now)
        elif locked.fare_mode == ScheduledRide.FareMode.BIDDING:
            ride_kwargs.update(
                status=Ride.Status.SEARCHING,
                passenger_offer_kobo=locked.passenger_offer_kobo,
                bidding_status=Ride.Bidding.OPEN,
                bidding_expires_at=now + BIDDING_WINDOW)
        else:
            ride_kwargs.update(status=Ride.Status.SEARCHING)
        ride = Ride.objects.create(**ride_kwargs)
        locked.ride = ride
        locked.status = ScheduledRide.Status.ACTIVATED
        locked.save(update_fields=["ride", "status", "updated_at"])
        pin = PickupPin.for_ride(ride)
    notify(locked.passenger_id, "scheduled_ride", "Your ride is live",
           f"Your scheduled trip from {locked.pickup_label} is now active. "
           f"Pickup PIN: {pin.pin} — give it to your driver at pickup.",
           ride=ride)
    if locked.driver_id:
        notify(locked.driver_id, "scheduled_ride", "Scheduled trip starting",
               f"Head to {locked.pickup_label} for your scheduled pickup.",
               ride=ride)
    return ride


@require_POST
@csrf_protect
def schedule_activate(request, scheduled_id=None):
    """Staff/system activation of one due scheduled ride."""
    err = require_staff(request)
    if err:
        return err
    data = body(request) or {}
    target_id = _scheduled_id(request, data, scheduled_id)
    scheduled = ScheduledRide.objects.filter(pk=target_id).first()
    if scheduled is None:
        return fail("Scheduled ride not found.", 404)
    if scheduled.ride_id:
        return ok({"ride_id": scheduled.ride_id, "already_activated": True,
                   "scheduled_ride": serialize(scheduled)})
    if scheduled.scheduled_for > timezone.now() + ACTIVATE_LEAD:
        return fail("This scheduled ride is not due yet.", 409)
    ride = activate_due(scheduled)
    if ride is None:
        return fail("This scheduled ride cannot be activated.", 409)
    scheduled.refresh_from_db()
    return ok({"ride_id": ride.pk, "ride_status": ride.status,
               "bidding_status": ride.bidding_status,
               "scheduled_ride": serialize(scheduled)})


def run_scheduled_maintenance(now=None):
    """Reminders + activation + expiry sweep. Idempotent; returns counts.

    - 60/15-minute reminders to passenger (and claimed driver), once each.
    - Activate rides due within ACTIVATE_LEAD.
    - Expire unclaimed rides more than EXPIRE_AFTER past their time instead
      of activating a stale trip (claimed rides still activate).
    """
    now = now or timezone.now()
    counts = {"reminder_60": 0, "reminder_15": 0, "activated": 0, "expired": 0}
    live = (ScheduledRide.Status.SCHEDULED, ScheduledRide.Status.DRIVER_CLAIMED)

    for field, lead, key, label in (
            ("reminder_60_sent_at", timedelta(minutes=60), "reminder_60", "in about 1 hour"),
            ("reminder_15_sent_at", timedelta(minutes=15), "reminder_15", "in about 15 minutes")):
        due = ScheduledRide.objects.filter(
            status__in=live, scheduled_for__gt=now,
            scheduled_for__lte=now + lead, **{f"{field}__isnull": True})
        for scheduled in due:
            # Conditional update first: only the winner notifies.
            won = ScheduledRide.objects.filter(
                pk=scheduled.pk, **{f"{field}__isnull": True}).update(**{field: now})
            if not won:
                continue
            counts[key] += 1
            notify(scheduled.passenger_id, "scheduled_ride", "Upcoming scheduled ride",
                   f"Your trip from {scheduled.pickup_label} to "
                   f"{scheduled.destination_label} is {label} "
                   f"({_when_text(scheduled)} Africa/Lagos).")
            if scheduled.driver_id:
                notify(scheduled.driver_id, "scheduled_ride", "Upcoming scheduled pickup",
                       f"Pickup at {scheduled.pickup_label} is {label} "
                       f"({_when_text(scheduled)} Africa/Lagos).")

    stale = ScheduledRide.objects.filter(
        status=ScheduledRide.Status.SCHEDULED, driver__isnull=True,
        scheduled_for__lt=now - EXPIRE_AFTER)
    for scheduled in stale:
        won = ScheduledRide.objects.filter(
            pk=scheduled.pk, status=ScheduledRide.Status.SCHEDULED,
            driver__isnull=True).update(status=ScheduledRide.Status.EXPIRED)
        if won:
            counts["expired"] += 1
            notify(scheduled.passenger_id, "scheduled_ride",
                   "Scheduled ride expired",
                   f"No driver was confirmed for your {_when_text(scheduled)} "
                   f"trip from {scheduled.pickup_label}, so it expired. "
                   "Please book again.")

    due = ScheduledRide.objects.filter(
        status__in=live, ride__isnull=True,
        scheduled_for__lte=now + ACTIVATE_LEAD).order_by("scheduled_for", "id")
    for scheduled in due:
        if activate_due(scheduled, now=now) is not None:
            counts["activated"] += 1
    return counts
