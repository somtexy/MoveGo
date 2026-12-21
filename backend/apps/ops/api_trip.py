"""MoveGo trip APIs: ratings, in-trip chat, pickup PIN, trip sharing, SOS,
cancellation and driver no-show.

Cancellation/no-show fees are RECORDED only (fee_status
"recorded_pending_collection"): there is no passenger wallet yet, so nothing
is charged here and the response says so honestly.
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Avg, Count, Q
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_POST

from apps.rides.models import Ride

from .helpers import body, fail, iso, notify, ok, require_user
from .models import (
    CancellationRecord, ChatMessage, PickupPin, PlatformConfig, Rating,
    SosAlert, TripShare,
)

CHAT_STATUSES = (Ride.Status.ASSIGNED, Ride.Status.ARRIVING, Ride.Status.ARRIVED,
                 Ride.Status.STARTED, Ride.Status.COMPLETED)
PIN_STATUSES = (Ride.Status.ASSIGNED, Ride.Status.ARRIVING, Ride.Status.ARRIVED,
                Ride.Status.STARTED)
SHARE_STATUSES = (Ride.Status.REQUESTED, Ride.Status.SEARCHING, Ride.Status.ASSIGNED,
                  Ride.Status.ARRIVING, Ride.Status.ARRIVED, Ride.Status.STARTED)
ASSIGNED_STATUSES = (Ride.Status.ASSIGNED, Ride.Status.ARRIVING, Ride.Status.ARRIVED)


def _participant_ride(request, ride_id):
    ride = Ride.objects.filter(pk=ride_id).first()
    if ride is None or request.user.pk not in (ride.passenger_id, ride.driver_id):
        return None
    return ride


def _cancel_pending_bids_offers(ride):
    try:
        from apps.rides.models import RideBid, RideOffer
    except Exception:
        return
    RideBid.objects.filter(ride=ride, status="pending").update(status="cancelled")
    RideOffer.objects.filter(ride=ride, status="pending").update(status="cancelled")


# ---------------------------------------------------------------- ratings

@require_POST
@csrf_protect
def rate_ride(request, ride_id):
    blocked = require_user(request)
    if blocked is not None:
        return blocked
    data = body(request)
    if data is None:
        return fail("Expected JSON.")
    ride = _participant_ride(request, ride_id)
    if ride is None:
        return fail("Ride not found.", 404)
    if ride.status != Ride.Status.COMPLETED:
        return fail("Only a completed ride can be rated.", 409)
    if ride.driver_id is None:
        return fail("Ride has no driver to rate.", 409)
    stars = data.get("stars")
    if isinstance(stars, bool) or not isinstance(stars, int) or not 1 <= stars <= 5:
        return fail("stars must be an integer from 1 to 5.")
    tags = data.get("tags") or []
    if (not isinstance(tags, list) or len(tags) > 5
            or any(not isinstance(t, str) or not t.strip() or len(t.strip()) > 40
                   for t in tags)):
        return fail("tags must be a list of up to 5 short strings.")
    comment = str(data.get("comment") or "").strip()
    if len(comment) > 500:
        return fail("comment is too long.")
    ratee_id = ride.driver_id if request.user.pk == ride.passenger_id else ride.passenger_id
    if Rating.objects.filter(ride=ride, rater_id=request.user.pk).exists():
        return fail("You have already rated this ride.", 409)
    try:
        with transaction.atomic():
            rating = Rating.objects.create(
                ride=ride, rater_id=request.user.pk, ratee_id=ratee_id,
                stars=stars, tags=[t.strip() for t in tags], comment=comment)
    except IntegrityError:
        return fail("You have already rated this ride.", 409)
    notify(ratee_id, "rating", "New rating",
           f"You received a {stars}-star rating.", ride=ride)
    return ok({"rating": {
        "id": rating.pk, "ride_id": ride.pk, "stars": rating.stars,
        "tags": rating.tags, "comment": rating.comment,
        "created_at": iso(rating.created_at),
    }}, status=201)


@require_GET
def ratings_summary(request, user_id):
    blocked = require_user(request)
    if blocked is not None:
        return blocked
    if not get_user_model().objects.filter(pk=user_id).exists():
        return fail("User not found.", 404)
    qs = Rating.objects.filter(ratee_id=user_id)
    agg = qs.aggregate(average=Avg("stars"), count=Count("id"))
    distribution = {str(stars): 0 for stars in range(1, 6)}
    for row in qs.values("stars").annotate(n=Count("id")):
        distribution[str(row["stars"])] = row["n"]
    average = agg["average"]
    return ok({
        "user_id": int(user_id),
        "average_stars": round(average, 2) if average is not None else None,
        "rating_count": agg["count"],
        "distribution": distribution,
    })


# ---------------------------------------------------------------- chat

def _message_data(message, viewer_id):
    return {
        "id": message.pk,
        "sender_id": message.sender_id,
        "mine": message.sender_id == viewer_id,
        "body": message.body,
        "created_at": iso(message.created_at),
        "read_at": iso(message.read_at),
    }


@require_GET
def chat_list(request, ride_id):
    blocked = require_user(request)
    if blocked is not None:
        return blocked
    ride = _participant_ride(request, ride_id)
    if ride is None:
        return fail("Ride not found.", 404)
    if ride.status not in CHAT_STATUSES:
        return fail("Chat opens once a driver is assigned.", 409)
    now = timezone.now()
    ride.chat_messages.filter(read_at__isnull=True).exclude(
        sender_id=request.user.pk).update(read_at=now)
    messages = list(ride.chat_messages.order_by("-created_at", "-id")[:200])
    messages.reverse()
    return ok({"messages": [_message_data(m, request.user.pk) for m in messages]})


@require_POST
@csrf_protect
def chat_post(request, ride_id):
    blocked = require_user(request)
    if blocked is not None:
        return blocked
    data = body(request)
    if data is None:
        return fail("Expected JSON.")
    ride = _participant_ride(request, ride_id)
    if ride is None:
        return fail("Ride not found.", 404)
    if ride.status not in CHAT_STATUSES:
        return fail("Chat opens once a driver is assigned.", 409)
    text = str(data.get("body") or data.get("message") or "").strip()
    if not text or len(text) > 1000:
        return fail("Message must be 1-1000 characters.")
    message = ChatMessage.objects.create(
        ride=ride, sender_id=request.user.pk, body=text)
    other_id = ride.driver_id if request.user.pk == ride.passenger_id else ride.passenger_id
    if other_id:
        notify(other_id, "chat", "New message", text[:160], ride=ride)
    return ok({"message": _message_data(message, request.user.pk)}, status=201)


# ---------------------------------------------------------------- pickup PIN

@require_GET
def pickup_pin(request, ride_id):
    blocked = require_user(request)
    if blocked is not None:
        return blocked
    ride = Ride.objects.filter(pk=ride_id, passenger_id=request.user.pk).first()
    if ride is None:
        return fail("Ride not found.", 404)
    if ride.driver_id is None or ride.status not in PIN_STATUSES:
        return fail("Pickup PIN is available once a driver is assigned.", 409)
    pin = PickupPin.for_ride(ride)
    return ok({
        "ride_id": ride.pk,
        "pin": pin.pin,
        "verified": pin.verified_at is not None,
        "verified_at": iso(pin.verified_at),
    })


@require_POST
@csrf_protect
def pickup_pin_verify(request, ride_id):
    blocked = require_user(request)
    if blocked is not None:
        return blocked
    data = body(request)
    if data is None:
        return fail("Expected JSON.")
    ride = Ride.objects.filter(pk=ride_id, driver_id=request.user.pk).first()
    if ride is None:
        return fail("Ride not found.", 404)
    if ride.status not in PIN_STATUSES:
        return fail("Pickup PIN cannot be verified in this ride state.", 409)
    submitted = str(data.get("pin") or "").strip()
    if not (submitted.isdigit() and len(submitted) == 4):
        return fail("Enter the passenger's 4-digit PIN.")
    with transaction.atomic():
        pin = PickupPin.for_ride(ride)
        pin = PickupPin.objects.select_for_update().get(pk=pin.pk)
        if pin.verified_at is not None:
            return ok({"ride_id": ride.pk, "verified": True,
                       "verified_at": iso(pin.verified_at),
                       "already_verified": True})
        if pin.attempts >= 5:
            return fail("Too many wrong PIN attempts. Ask the passenger to "
                        "contact MoveGo support.", 429)
        if submitted != pin.pin:
            pin.attempts += 1
            pin.save(update_fields=["attempts"])
            return JsonResponse(
                {"error": "Wrong PIN.",
                 "attempts_remaining": max(0, 5 - pin.attempts)},
                status=400, headers={"Cache-Control": "no-store"})
        pin.verified_at = timezone.now()
        pin.save(update_fields=["verified_at"])
    notify(ride.passenger_id, "pickup_pin", "Pickup confirmed",
           "Your driver confirmed your pickup PIN.", ride=ride)
    return ok({"ride_id": ride.pk, "verified": True,
               "verified_at": iso(pin.verified_at), "already_verified": False})


# ---------------------------------------------------------------- trip share

@require_POST
@csrf_protect
def trip_share_create(request, ride_id):
    blocked = require_user(request)
    if blocked is not None:
        return blocked
    ride = Ride.objects.filter(pk=ride_id, passenger_id=request.user.pk).first()
    if ride is None:
        return fail("Ride not found.", 404)
    if ride.status not in SHARE_STATUSES:
        return fail("This trip can no longer be shared.", 409)
    share = TripShare.objects.create(
        ride=ride, created_by_id=request.user.pk,
        expires_at=timezone.now() + timedelta(hours=6))
    return ok({
        "token": share.token,
        "path": f"/app/passenger/share.html?token={share.token}",
        "expires_at": iso(share.expires_at),
    }, status=201)


@require_GET
def trip_share_public(request, token):
    """Public watcher view: no auth, no passenger phone or coordinates."""
    share = TripShare.objects.select_related("ride").filter(token=token).first()
    if share is None or not share.is_live:
        return fail("This trip link is no longer active.", 404)
    ride = share.ride
    data = {
        "status": ride.status,
        "pickup": ride.pickup_label,
        "destination": ride.destination_label,
        "category": ride.category,
        "driver": None,
        "driver_location": None,
        "expires_at": iso(share.expires_at),
    }
    if ride.driver_id:
        profile = getattr(ride.driver, "driver_profile", None)
        if profile is not None:
            first_name = (profile.first_name
                          or (profile.full_name or "").split(" ")[0]
                          or ride.driver.first_name or "")
            data["driver"] = {"first_name": first_name,
                              "plate_number": profile.plate_number}
            location = getattr(profile, "latest_location", None)
            if location is not None:
                data["driver_location"] = {
                    "latitude": location.latitude,
                    "longitude": location.longitude,
                    "updated_at": iso(location.updated_at),
                }
    return ok(data)


# ---------------------------------------------------------------- SOS

@require_POST
@csrf_protect
def sos_create(request):
    blocked = require_user(request)
    if blocked is not None:
        return blocked
    data = body(request)
    if data is None:
        return fail("Expected JSON.")
    ride = None
    ride_id = data.get("ride_id")
    if ride_id is not None:
        if isinstance(ride_id, bool) or not isinstance(ride_id, int):
            return fail("ride_id must be an integer.")
        ride = _participant_ride(request, ride_id)
        if ride is None:
            return fail("Ride not found.", 404)
    latitude = data.get("latitude")
    longitude = data.get("longitude")
    for value, limit, name in ((latitude, 90, "latitude"),
                               (longitude, 180, "longitude")):
        if value is not None and (isinstance(value, bool)
                                  or not isinstance(value, (int, float))
                                  or not -limit <= value <= limit):
            return fail(f"Invalid {name}.")
    note = str(data.get("note") or "").strip()
    if len(note) > 500:
        return fail("note is too long.")
    alert = SosAlert.objects.create(
        ride=ride, raised_by_id=request.user.pk,
        latitude=latitude, longitude=longitude, note=note)
    staff_ids = list(get_user_model().objects.filter(
        is_active=True).filter(
        Q(is_staff=True) | Q(is_superuser=True)).values_list("pk", flat=True))
    for staff_id in staff_ids:
        notify(staff_id, "sos", "SOS alert",
               note or "A MoveGo user raised an SOS alert.", ride=ride)
    return ok({
        "sos_id": alert.pk,
        "status": alert.status,
        "ride_id": ride.pk if ride else None,
        "staff_notified": len(staff_ids),
        "created_at": iso(alert.created_at),
    }, status=201)


# ---------------------------------------------------------------- cancellation

def _fare_kobo(ride):
    return ride.agreed_fare_kobo or ride.final_fare_kobo or ride.estimated_fare_kobo or 0


@require_POST
@csrf_protect
def cancel_ride(request, ride_id):
    blocked = require_user(request)
    if blocked is not None:
        return blocked
    data = body(request) or {}
    reason = str(data.get("reason") or "").strip()
    if len(reason) > 255:
        return fail("reason is too long.")
    config = PlatformConfig.load()
    with transaction.atomic():
        ride = Ride.objects.select_for_update().filter(pk=ride_id).first()
        if ride is None or request.user.pk not in (ride.passenger_id, ride.driver_id):
            return fail("Ride not found.", 404)
        is_passenger = request.user.pk == ride.passenger_id
        if ride.status in (Ride.Status.STARTED, Ride.Status.COMPLETED,
                           Ride.Status.CANCELLED):
            return fail("This ride can no longer be cancelled here.", 409)
        fee = 0
        returned_to_search = False
        if is_passenger:
            if ride.status in ASSIGNED_STATUSES:
                # updated_at proxies assignment time (no assigned_at field).
                elapsed = (timezone.now() - ride.updated_at).total_seconds()
                if elapsed > config.cancellation_free_window_s:
                    fee = min(config.cancellation_fee_cap_kobo,
                              _fare_kobo(ride) * config.cancellation_fee_bps // 10000)
            ride.status = Ride.Status.CANCELLED
            ride.save(update_fields=["status", "updated_at"])
            _cancel_pending_bids_offers(ride)
            other_id = ride.driver_id
            title = "Ride cancelled by passenger"
        else:
            # Driver cancel: ride goes back to searching for another driver.
            if ride.status not in ASSIGNED_STATUSES:
                return fail("This ride can no longer be cancelled here.", 409)
            other_id = ride.passenger_id
            ride.driver = None
            ride.status = Ride.Status.SEARCHING
            if ride.bidding_status == Ride.Bidding.CLOSED:
                ride.bidding_status = Ride.Bidding.OPEN
                ride.agreed_fare_kobo = None
                ride.agreed_at = None
            ride.save(update_fields=["driver", "status", "bidding_status",
                                     "agreed_fare_kobo", "agreed_at", "updated_at"])
            returned_to_search = True
            title = "Driver cancelled — finding you another driver"
        record = CancellationRecord.objects.create(
            ride=ride, cancelled_by_id=request.user.pk,
            by_role="passenger" if is_passenger else "driver",
            reason=reason, fee_kobo=fee,
            ride_returned_to_search=returned_to_search)
    if other_id:
        notify(other_id, "cancellation", title,
               reason or title, ride=ride)
    return ok({
        "ride_id": ride.pk,
        "status": ride.status,
        "cancelled_by": record.by_role,
        "ride_returned_to_search": returned_to_search,
        "fee_kobo": fee,
        # Recorded only: no passenger wallet exists yet, nothing was charged.
        "fee_status": "recorded_pending_collection" if fee else "none",
    })


@require_POST
@csrf_protect
def no_show(request, ride_id):
    blocked = require_user(request)
    if blocked is not None:
        return blocked
    data = body(request) or {}
    reason = str(data.get("reason") or "").strip()
    if len(reason) > 255:
        return fail("reason is too long.")
    config = PlatformConfig.load()
    with transaction.atomic():
        ride = Ride.objects.select_for_update().filter(
            pk=ride_id, driver_id=request.user.pk).first()
        if ride is None:
            return fail("Ride not found.", 404)
        if ride.status != Ride.Status.ARRIVED:
            return fail("No-show can only be reported after you have arrived.", 409)
        # updated_at proxies arrival time (no arrived_at field).
        waited = (timezone.now() - ride.updated_at).total_seconds()
        if waited < config.no_show_wait_s:
            return fail(
                f"Please wait {int(config.no_show_wait_s - waited)} more "
                "seconds for the passenger.", 409)
        fee = config.no_show_fee_kobo
        ride.status = Ride.Status.CANCELLED
        ride.save(update_fields=["status", "updated_at"])
        _cancel_pending_bids_offers(ride)
        CancellationRecord.objects.create(
            ride=ride, cancelled_by_id=request.user.pk, by_role="driver",
            reason=reason, fee_kobo=fee, no_show=True)
    notify(ride.passenger_id, "cancellation", "Driver reported a no-show",
           "Your driver waited at pickup and reported a no-show.", ride=ride)
    return ok({
        "ride_id": ride.pk,
        "status": ride.status,
        "no_show": True,
        "fee_kobo": fee,
        # Recorded only: no passenger wallet exists yet, nothing was charged.
        "fee_status": "recorded_pending_collection" if fee else "none",
    })
