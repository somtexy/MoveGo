"""inDrive-style bidding for MoveGo.

Passenger proposes a price (validated against a server floor), nearby approved
drivers accept it, pass, or counter. Passenger picks a counter, or a driver
accepts the passenger price directly. Either way the agreed price is locked
server-side into Ride.agreed_fare_kobo AND Ride.final_fare_kobo, so cash and
Paystack (payment_api reads final_fare_kobo first) charge the agreed amount.
Browser prices are proposals only; every amount is re-validated here.

Real-time delivery is polling (same as dispatch); push (FCM) is still needed
for instant driver pings in production.
"""
import json
import math
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_POST

from apps.accounts.models import RiderProfile
from apps.drivers.models import DriverLocation, DriverProfile
from .discovery_api import distance_km, LOCATION_TTL_SECONDS, MAX_ACCURACY_M, MAX_RADIUS_KM
from .models import Ride
from .offer_models import RideOffer
from .bid_models import RideBid

WAITING = (Ride.Status.REQUESTED, Ride.Status.SEARCHING)
ACTIVE_DRIVER = (Ride.Status.ASSIGNED, Ride.Status.ARRIVING, Ride.Status.ARRIVED, Ride.Status.STARTED)


def cfg(name, default):
    return getattr(settings, name, default)


def floor_kobo(ride):
    """Minimum acceptable offer: max(₦500, 60% of suggested fare) by default."""
    base = int(cfg('MOVEGO_BID_FLOOR_KOBO', 50000))
    ratio = float(cfg('MOVEGO_BID_FLOOR_RATIO', 0.60))
    suggested = ride.estimated_fare_kobo or 0
    return max(base, math.ceil(suggested * ratio))


def cap_kobo(ride):
    """Anti-typo ceiling: 200% of suggested fare (passenger) by default."""
    ratio = float(cfg('MOVEGO_BID_CAP_RATIO', 2.0))
    suggested = ride.estimated_fare_kobo or 0
    return max(floor_kobo(ride), math.ceil(suggested * ratio)) if suggested else 10_000_000


def error(message, status, **extra):
    return JsonResponse({'error': message, **extra}, status=status,
                        headers={'Cache-Control': 'no-store'})


def ok(data, status=200):
    return JsonResponse(data, status=status, headers={'Cache-Control': 'no-store'})


def passenger_denied(request):
    if not request.user.is_authenticated:
        return error('Login required.', 401)
    if not RiderProfile.objects.filter(user=request.user, role=RiderProfile.Role.PASSENGER,
                                       phone_verified=True).exists():
        return error('Verified passenger required.', 403)
    return None


def driver_profile(request):
    if not request.user.is_authenticated:
        return None, error('Login required.', 401)
    profile = DriverProfile.objects.filter(user=request.user).first()
    if not profile or not RiderProfile.objects.filter(
            user=request.user, role=RiderProfile.Role.DRIVER, phone_verified=True).exists():
        return None, error('Verified driver required.', 403)
    return profile, None


def payload(request, keys):
    if request.content_type != 'application/json' or len(request.body) > 1024:
        return None
    try:
        data = json.loads(request.body)
    except (ValueError, UnicodeError):
        return None
    if not isinstance(data, dict) or set(data) != set(keys):
        return None
    return data


def valid_amount(value):
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def expire_bidding(ride, now):
    """Close an open bidding window whose time has passed. Caller holds lock."""
    if ride.bidding_status == Ride.Bidding.OPEN and ride.bidding_expires_at and ride.bidding_expires_at <= now:
        Ride.objects.filter(pk=ride.pk, bidding_status=Ride.Bidding.OPEN).update(
            bidding_status=Ride.Bidding.EXPIRED)
        RideBid.objects.filter(ride=ride, status=RideBid.Status.PENDING).update(
            status=RideBid.Status.EXPIRED, responded_at=now)
        ride.bidding_status = Ride.Bidding.EXPIRED
        return True
    return False


def fresh_location(profile, now):
    return DriverLocation.objects.filter(
        driver=profile, updated_at__gt=now - timedelta(seconds=LOCATION_TTL_SECONDS),
        accuracy_m__gte=0, accuracy_m__lte=MAX_ACCURACY_M).first()


def driver_eligible(profile, ride, now):
    """Returns (distance_km, None) or (None, error_response)."""
    if profile.review_status != DriverProfile.Review.APPROVED or not profile.is_online:
        return None, error('Driver must be approved and online.', 403)
    loc = fresh_location(profile, now)
    if not loc or not all(math.isfinite(float(n)) for n in (loc.latitude, loc.longitude)):
        return None, error('Share fresh GPS to bid.', 403)
    if ride.pickup_latitude is None or ride.pickup_longitude is None:
        return None, error('Missing pickup coordinates.', 422)
    d = distance_km(ride.pickup_latitude, ride.pickup_longitude, loc.latitude, loc.longitude)
    if d > MAX_RADIUS_KM:
        return None, error('Driver is no longer near pickup.', 409)
    if Ride.objects.filter(driver_id=profile.user_id, status__in=ACTIVE_DRIVER).exists():
        return None, error('Driver already has an active trip.', 409)
    return d, None


def eta_min(distance):
    return max(1, math.ceil(distance / 25 * 60))  # ~25 km/h city average


def lock_agreement(ride, driver_id, amount_kobo, now, chosen_bid=None):
    """Atomically assign driver + lock price. Returns True if this caller won.

    Conditional update is the race guard: two simultaneous accepts / a
    passenger pick racing a driver accept — exactly one updates the row.
    """
    updated = Ride.objects.filter(
        pk=ride.pk, status__in=WAITING, driver__isnull=True,
        bidding_status=Ride.Bidding.OPEN).update(
        driver_id=driver_id, status=Ride.Status.ASSIGNED,
        agreed_fare_kobo=amount_kobo, final_fare_kobo=amount_kobo,
        bidding_status=Ride.Bidding.CLOSED, agreed_at=now)
    if not updated:
        return False
    if chosen_bid is not None:
        RideBid.objects.filter(pk=chosen_bid.pk, status=RideBid.Status.PENDING).update(
            status=RideBid.Status.ACCEPTED, responded_at=now)
    RideBid.objects.filter(ride_id=ride.pk, status=RideBid.Status.PENDING).update(
        status=RideBid.Status.CANCELLED, responded_at=now)
    RideOffer.objects.filter(ride_id=ride.pk, status=RideOffer.Status.PENDING).update(
        status=RideOffer.Status.CANCELLED, responded_at=now)
    return True


def bid_json(bid):
    profile = DriverProfile.objects.filter(user_id=bid.driver_id).first()
    return {
        'bid_id': bid.pk, 'amount_kobo': bid.amount_kobo,
        'driver_name': (profile.full_name or 'Driver') if profile else 'Driver',
        'rating': None,  # No ratings backend yet; UI shows "New driver".
        'car': f"{profile.vehicle_color} {profile.vehicle_make} {profile.vehicle_model}".strip() if profile else '',
        'plate_number': profile.plate_number if profile else '',
        'distance_m': bid.distance_m, 'eta_min': bid.eta_min,
        'expires_at': bid.expires_at.isoformat(),
    }


def ride_state(ride, now):
    counters = [bid_json(b) for b in RideBid.objects.filter(
        ride=ride, status=RideBid.Status.PENDING, expires_at__gt=now)]
    return {
        'ride_id': ride.pk, 'status': ride.status,
        'bidding_status': ride.bidding_status,
        'suggested_fare_kobo': ride.estimated_fare_kobo,
        'passenger_offer_kobo': ride.passenger_offer_kobo,
        'agreed_fare_kobo': ride.agreed_fare_kobo,
        'final_fare_kobo': ride.final_fare_kobo,
        'floor_kobo': floor_kobo(ride), 'cap_kobo': cap_kobo(ride),
        'bidding_expires_at': ride.bidding_expires_at.isoformat() if ride.bidding_expires_at else None,
        'counters': counters,
    }


@require_POST
@csrf_protect
def open_bidding(request, ride_id):
    denied = passenger_denied(request)
    if denied is not None:
        return denied
    data = payload(request, {'offer_kobo'})
    if data is None or not valid_amount(data['offer_kobo']):
        return error('Send your offer price in kobo.', 400)
    with transaction.atomic():
        ride = Ride.objects.select_for_update().filter(pk=ride_id, passenger_id=request.user.pk).first()
        if ride is None:
            return error('Ride not found.', 404)
        if ride.status not in WAITING or ride.driver_id is not None:
            return error('This ride cannot open bidding.', 409)
        if ride.pickup_latitude is None or ride.pickup_longitude is None:
            return error('Missing pickup coordinates.', 422)
        now = timezone.now()
        expire_bidding(ride, now)
        if ride.bidding_status == Ride.Bidding.OPEN:
            return error('Bidding is already open.', 409)
        if ride.bidding_status == Ride.Bidding.CLOSED:
            return error('Price already agreed.', 409)
        floor, cap = floor_kobo(ride), cap_kobo(ride)
        if data['offer_kobo'] < floor:
            return error('Offer is below the minimum for this trip.', 422,
                         floor_kobo=floor, suggested_fare_kobo=ride.estimated_fare_kobo)
        if data['offer_kobo'] > cap:
            return error('Offer looks like a typing mistake; it is above the maximum.', 422, cap_kobo=cap)
        seconds = int(cfg('MOVEGO_BIDDING_SECONDS', 180))
        # A fresh round: clear stale bids from any previous round.
        RideBid.objects.filter(ride=ride, status=RideBid.Status.PENDING).update(
            status=RideBid.Status.CANCELLED, responded_at=now)
        Ride.objects.filter(pk=ride.pk).update(
            passenger_offer_kobo=data['offer_kobo'], bidding_status=Ride.Bidding.OPEN,
            bidding_expires_at=now + timedelta(seconds=seconds), status=Ride.Status.SEARCHING)
        ride.refresh_from_db()
        return ok(ride_state(ride, now), status=201)


@require_GET
def bidding_state(request, ride_id):
    denied = passenger_denied(request)
    if denied is not None:
        return denied
    with transaction.atomic():
        ride = Ride.objects.select_for_update().filter(pk=ride_id, passenger_id=request.user.pk).first()
        if ride is None:
            return error('Ride not found.', 404)
        now = timezone.now()
        expire_bidding(ride, now)
        ride.refresh_from_db()
        return ok(ride_state(ride, now))


@require_POST
@csrf_protect
def cancel_bidding(request, ride_id):
    denied = passenger_denied(request)
    if denied is not None:
        return denied
    if payload(request, set()) is None:
        return error('Send an empty JSON object.', 400)
    with transaction.atomic():
        ride = Ride.objects.select_for_update().filter(pk=ride_id, passenger_id=request.user.pk).first()
        if ride is None:
            return error('Ride not found.', 404)
        now = timezone.now()
        expire_bidding(ride, now)
        if ride.bidding_status != Ride.Bidding.OPEN:
            return error('Bidding is not open.', 409)
        Ride.objects.filter(pk=ride.pk, bidding_status=Ride.Bidding.OPEN).update(
            bidding_status=Ride.Bidding.CANCELLED, status=Ride.Status.REQUESTED)
        RideBid.objects.filter(ride=ride, status=RideBid.Status.PENDING).update(
            status=RideBid.Status.CANCELLED, responded_at=now)
        ride.refresh_from_db()
        return ok(ride_state(ride, now))


@require_POST
@csrf_protect
def choose_counter(request, ride_id):
    denied = passenger_denied(request)
    if denied is not None:
        return denied
    data = payload(request, {'bid_id'})
    if data is None or not valid_amount(data['bid_id']):
        return error('Choose a driver counter.', 400)
    with transaction.atomic():
        ride = Ride.objects.select_for_update().filter(pk=ride_id, passenger_id=request.user.pk).first()
        if ride is None:
            return error('Ride not found.', 404)
        now = timezone.now()
        expire_bidding(ride, now)
        if ride.bidding_status != Ride.Bidding.OPEN or ride.driver_id is not None:
            return error('Bidding is no longer open.', 409)
        bid = RideBid.objects.select_for_update().filter(
            pk=data['bid_id'], ride=ride, status=RideBid.Status.PENDING, expires_at__gt=now).first()
        if bid is None:
            return error('That counter is no longer available.', 409)
        profile = DriverProfile.objects.filter(user_id=bid.driver_id).first()
        if profile is None:
            return error('Driver unavailable.', 409)
        _, denied2 = driver_eligible(profile, ride, now)
        if denied2 is not None:
            return error('That driver is no longer available. Pick another counter.', 409)
        # Amount comes from the stored bid, never from the browser.
        if not lock_agreement(ride, bid.driver_id, bid.amount_kobo, now, chosen_bid=bid):
            return error('Ride was just claimed or cancelled.', 409)
        ride.refresh_from_db()
        return ok(ride_state(ride, now))


@require_GET
def driver_open_bids(request):
    profile, denied = driver_profile(request)
    if denied is not None:
        return denied
    if profile.review_status != DriverProfile.Review.APPROVED or not profile.is_online:
        return ok({'rides': []})
    now = timezone.now()
    loc = fresh_location(profile, now)
    if not loc:
        return ok({'rides': []})
    if Ride.objects.filter(driver_id=request.user.pk, status__in=ACTIVE_DRIVER).exists():
        return ok({'rides': []})
    passed = RideBid.objects.filter(driver_id=request.user.pk,
                                    status__in=[RideBid.Status.PASSED, RideBid.Status.WITHDRAWN]
                                    ).values_list('ride_id', flat=True)
    rides = Ride.objects.filter(
        bidding_status=Ride.Bidding.OPEN, bidding_expires_at__gt=now,
        status__in=WAITING, driver__isnull=True).exclude(
        passenger_id=request.user.pk).exclude(pk__in=passed).order_by('bidding_expires_at')[:20]
    out = []
    for ride in rides:
        if ride.pickup_latitude is None:
            continue
        d = distance_km(ride.pickup_latitude, ride.pickup_longitude, loc.latitude, loc.longitude)
        if d > MAX_RADIUS_KM:
            continue
        mine = RideBid.objects.filter(ride=ride, driver_id=request.user.pk,
                                      status=RideBid.Status.PENDING).first()
        out.append({
            'ride_id': ride.pk, 'pickup': ride.pickup_label, 'destination': ride.destination_label,
            'category': ride.category, 'passenger_offer_kobo': ride.passenger_offer_kobo,
            'suggested_fare_kobo': ride.estimated_fare_kobo,
            'distance_m': round(d * 1000), 'eta_min': eta_min(d),
            'bidding_expires_at': ride.bidding_expires_at.isoformat(),
            'my_counter_kobo': mine.amount_kobo if mine else None,
        })
    return ok({'rides': out})


@require_POST
@csrf_protect
def driver_respond(request, ride_id):
    profile, denied = driver_profile(request)
    if denied is not None:
        return denied
    data = payload(request, {'action', 'amount_kobo'}) or payload(request, {'action'})
    if data is None or data.get('action') not in ('accept', 'counter', 'decline'):
        return error('Expected accept, counter or decline.', 400)
    with transaction.atomic():
        ride = Ride.objects.select_for_update().filter(pk=ride_id).first()
        if ride is None:
            return error('Ride not found.', 404)
        if ride.passenger_id == request.user.pk:
            return error('You cannot bid on your own ride.', 403)
        now = timezone.now()
        expire_bidding(ride, now)
        if ride.bidding_status != Ride.Bidding.OPEN or ride.driver_id is not None or ride.status not in WAITING:
            return error('Bidding is no longer open.', 409)
        if data['action'] == 'decline':
            RideBid.objects.update_or_create(
                ride=ride, driver_id=request.user.pk, status=RideBid.Status.PASSED,
                defaults={'amount_kobo': ride.passenger_offer_kobo or floor_kobo(ride),
                          'expires_at': ride.bidding_expires_at, 'responded_at': now})
            return ok({'state': 'passed', 'ride_id': ride.pk})
        distance, denied2 = driver_eligible(profile, ride, now)
        if denied2 is not None:
            return denied2
        if data['action'] == 'accept':
            amount = ride.passenger_offer_kobo
            if not amount:
                return error('No passenger offer to accept.', 409)
            if not lock_agreement(ride, request.user.pk, amount, now):
                return error('Ride was just claimed or cancelled.', 409)
            return ok({'state': 'assigned', 'ride_id': ride.pk, 'agreed_fare_kobo': amount})
        # counter
        amount = data.get('amount_kobo')
        if not valid_amount(amount):
            return error('Send your counter price in kobo.', 400)
        floor = floor_kobo(ride)
        counter_cap = max(cap_kobo(ride), math.ceil((ride.estimated_fare_kobo or 0) *
                                                     float(cfg('MOVEGO_COUNTER_CAP_RATIO', 3.0))))
        if amount < floor:
            return error('Counter is below the minimum for this trip.', 422, floor_kobo=floor)
        if amount > counter_cap:
            return error('Counter is above the maximum for this trip.', 422, cap_kobo=counter_cap)
        bid, _ = RideBid.objects.update_or_create(
            ride=ride, driver_id=request.user.pk, status=RideBid.Status.PENDING,
            defaults={'amount_kobo': amount, 'distance_m': round(distance * 1000),
                      'eta_min': eta_min(distance), 'expires_at': ride.bidding_expires_at,
                      'responded_at': None})
        return ok({'state': 'counter_sent', 'bid_id': bid.pk, 'amount_kobo': amount}, status=201)


@require_POST
@csrf_protect
def driver_withdraw(request, bid_id):
    profile, denied = driver_profile(request)
    if denied is not None:
        return denied
    if payload(request, set()) is None:
        return error('Send an empty JSON object.', 400)
    changed = RideBid.objects.filter(pk=bid_id, driver_id=request.user.pk,
                                     status=RideBid.Status.PENDING).update(
        status=RideBid.Status.WITHDRAWN, responded_at=timezone.now())
    if not changed:
        return error('Counter not found or no longer pending.', 409)
    return ok({'state': 'withdrawn'})
