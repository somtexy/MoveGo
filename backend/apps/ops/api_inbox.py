"""Ops inbox APIs: tariffs, notifications, device tokens/push, support.

Suggested routes (integrator wires config/urls):
    GET  /api/ops/tariffs/               tariffs_list
    POST /api/ops/tariffs/quote/         tariff_quote
    GET  /api/ops/notifications/         notifications_list
    POST /api/ops/notifications/read/    notifications_read
    POST /api/ops/device-token/          device_token_register
    GET  /api/ops/push-status/           push_status
    POST /api/ops/support/               support_create
    GET  /api/ops/support/               support_list

Money is integer kobo, server-owned. Tariff rows are seeded once from the
starter defaults (apps.rides.fare_api.TARIFFS + Keke) and never overwritten,
so operator edits in the admin console survive re-seeding.
"""
from django.utils import timezone
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_POST

from apps.rides.fare_api import TARIFFS as _STARTER_TARIFFS
from apps.rides.models import Ride

from .helpers import body, fail, iso, naira, notify, ok, push_configured, require_user
from .models import DeviceToken, Notification, SupportTicket, Tariff

# (base, per_km, per_min, minimum) in naira. Keke (tricycle) added 2026-12-20.
DEFAULT_TARIFFS_NAIRA = {**_STARTER_TARIFFS, "Keke": (500, 150, 25, 800)}

MAX_DISTANCE_M = 300_000
MAX_DURATION_S = 86_400


def seed_tariffs():
    """Create missing Tariff rows from defaults; never overwrite operator edits."""
    for category, (base, per_km, per_min, minimum) in DEFAULT_TARIFFS_NAIRA.items():
        Tariff.objects.get_or_create(
            category=category,
            defaults={
                "base_kobo": base * 100,
                "per_km_kobo": per_km * 100,
                "per_min_kobo": per_min * 100,
                "minimum_kobo": minimum * 100,
                "is_active": True,
            },
        )
    return Tariff.objects.filter(is_active=True).order_by("category")


def active_tariff(category):
    """Seed defaults, then return the active Tariff for category or None.

    A category the operator deactivated stays rejected even though it is in
    the defaults; a missing default category is created by the seed.
    """
    if not isinstance(category, str) or not category.strip():
        return None
    seed_tariffs()
    return Tariff.objects.filter(category=category.strip(), is_active=True).first()


def serialize_tariff(tariff):
    return {
        "category": tariff.category,
        "base_kobo": tariff.base_kobo,
        "per_km_kobo": tariff.per_km_kobo,
        "per_min_kobo": tariff.per_min_kobo,
        "minimum_kobo": tariff.minimum_kobo,
        "base_naira": naira(tariff.base_kobo),
        "per_km_naira": naira(tariff.per_km_kobo),
        "per_min_naira": naira(tariff.per_min_kobo),
        "minimum_naira": naira(tariff.minimum_kobo),
        "is_active": tariff.is_active,
        "currency": "NGN",
    }


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def valid_distance_duration(data):
    """Return (distance_m, duration_s) or None when present-but-invalid.

    Returns (None, None) when both are absent (caller decides if required).
    """
    distance = data.get("distance_m")
    duration = data.get("duration_s")
    if distance is None and duration is None:
        return None, None
    if not _is_int(distance) or not _is_int(duration):
        return False, False
    if not (0 < distance <= MAX_DISTANCE_M and 0 <= duration <= MAX_DURATION_S):
        return False, False
    return distance, duration


@require_GET
def tariffs_list(request):
    err = require_user(request)
    if err:
        return err
    tariffs = seed_tariffs()
    return ok({"tariffs": [serialize_tariff(t) for t in tariffs]})


@require_POST
@csrf_protect
def tariff_quote(request):
    err = require_user(request)
    if err:
        return err
    data = body(request)
    if data is None:
        return fail("Expected a small JSON request.")
    tariff = active_tariff(data.get("category"))
    if tariff is None:
        return fail("Unknown or inactive category.", 422)
    distance, duration = valid_distance_duration(data)
    if not distance:
        return fail("distance_m and duration_s are required and must be in range.")
    quote = tariff.quote_kobo(distance, duration)
    return ok({
        "category": tariff.category,
        "distance_m": distance,
        "duration_s": duration,
        "estimated_fare_kobo": quote,
        "estimated_fare_naira": naira(quote),
        "currency": "NGN",
        "tariff": serialize_tariff(tariff),
    })


def serialize_notification(note):
    return {
        "id": note.pk,
        "kind": note.kind,
        "title": note.title,
        "body": note.body,
        "ride_id": note.ride_id,
        "read": note.read_at is not None,
        "read_at": iso(note.read_at),
        "created_at": iso(note.created_at),
    }


@require_GET
def notifications_list(request):
    err = require_user(request)
    if err:
        return err
    try:
        limit = int(request.GET.get("limit", 50))
    except (TypeError, ValueError):
        return fail("limit must be an integer.")
    limit = max(1, min(limit, 100))
    mine = Notification.objects.filter(user=request.user)
    unread = mine.filter(read_at__isnull=True).count()
    notes = mine.order_by("-created_at", "-id")[:limit]
    return ok({
        "notifications": [serialize_notification(n) for n in notes],
        "unread_count": unread,
    })


@require_POST
@csrf_protect
def notifications_read(request):
    err = require_user(request)
    if err:
        return err
    data = body(request)
    if data is None:
        return fail("Expected a small JSON request.")
    mine = Notification.objects.filter(user=request.user, read_at__isnull=True)
    if data.get("all") is True:
        updated = mine.update(read_at=timezone.now())
    else:
        ids = data.get("ids")
        if not isinstance(ids, list) or not ids or len(ids) > 200 \
                or any(not _is_int(i) for i in ids):
            return fail("Send ids (list of integers) or all=true.")
        updated = mine.filter(pk__in=ids).update(read_at=timezone.now())
    unread = Notification.objects.filter(
        user=request.user, read_at__isnull=True).count()
    return ok({"updated": updated, "unread_count": unread})


@require_POST
@csrf_protect
def device_token_register(request):
    err = require_user(request)
    if err:
        return err
    data = body(request)
    if data is None:
        return fail("Expected a small JSON request.")
    token = data.get("token")
    platform = data.get("platform", "android")
    if not isinstance(token, str) or not (10 <= len(token.strip()) <= 512):
        return fail("A valid device token is required.")
    if platform not in ("android", "ios", "web"):
        return fail("platform must be android, ios or web.")
    # A token belongs to whoever is signed in on that device now: reassign.
    device, created = DeviceToken.objects.update_or_create(
        token=token.strip(),
        defaults={"user": request.user, "platform": platform},
    )
    return ok({
        "registered": True,
        "created": created,
        "platform": device.platform,
        "push_configured": push_configured(),
    }, status=201 if created else 200)


@require_GET
def push_status(request):
    err = require_user(request)
    if err:
        return err
    configured = push_configured()
    return ok({
        "push_configured": configured,
        "provider": "fcm" if configured else None,
        "device_tokens": DeviceToken.objects.filter(user=request.user).count(),
        "note": ("Push is configured; notifications also land in-app."
                 if configured else
                 "Push is not configured on the server yet; notifications "
                 "are delivered in-app only."),
    })


def serialize_ticket(ticket):
    return {
        "id": ticket.pk,
        "category": ticket.category,
        "subject": ticket.subject,
        "details": ticket.details,
        "status": ticket.status,
        "admin_reply": ticket.admin_reply,
        "ride_id": ticket.ride_id,
        "created_at": iso(ticket.created_at),
        "updated_at": iso(ticket.updated_at),
    }


@require_POST
@csrf_protect
def support_create(request):
    err = require_user(request)
    if err:
        return err
    data = body(request)
    if data is None:
        return fail("Expected a small JSON request.")
    category = data.get("category")
    subject = data.get("subject")
    details = data.get("details")
    if not isinstance(category, str) or not category.strip() or len(category) > 60:
        return fail("category is required (max 60 characters).")
    if not isinstance(subject, str) or not subject.strip() or len(subject) > 160:
        return fail("subject is required (max 160 characters).")
    if not isinstance(details, str) or not details.strip() or len(details) > 4000:
        return fail("details is required (max 4000 characters).")
    ride = None
    ride_id = data.get("ride_id")
    if ride_id is not None:
        if not _is_int(ride_id):
            return fail("ride_id must be an integer.")
        # Only trips the user was part of can be attached.
        ride = Ride.objects.filter(pk=ride_id).filter(
            passenger=request.user).first() or Ride.objects.filter(
            pk=ride_id, driver=request.user).first()
        if ride is None:
            return fail("That trip was not found for your account.", 404)
    ticket = SupportTicket.objects.create(
        user=request.user, ride=ride, category=category.strip(),
        subject=subject.strip(), details=details.strip())
    notify(request.user.pk, "support", "Support ticket received",
           f"We received your ticket: {ticket.subject}", ride=ride)
    return ok({"ticket": serialize_ticket(ticket)}, status=201)


@require_GET
def support_list(request):
    err = require_user(request)
    if err:
        return err
    tickets = SupportTicket.objects.filter(user=request.user) \
        .order_by("-created_at", "-id")[:100]
    return ok({"tickets": [serialize_ticket(t) for t in tickets]})
