"""MoveGo admin/ops console API (staff only).

Wired by the integrator under /api/ops/admin/... :
  overview/ rides/ drivers/ drivers/<id>/review/ payouts/
  payouts/<id>/review/ support/ support/<id>/reply/ tariffs/ config/
  sos/ sos/<id>/resolve/ users/<id>/suspend/ scheduled/

Money is integer kobo, server-owned. KYC document files are private
storage: this API never returns document URLs (only has_* booleans and
a masked NIN suffix).
"""
import re

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Count, Sum
from django.utils import timezone
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.accounts.models import RiderProfile
from apps.drivers.models import DriverProfile
from apps.rides.models import Ride

from . import helpers
from .helpers import body, fail, iso, ledger, notify, ok, require_staff
from .models import (
    LedgerEntry, PayoutRequest, PlatformConfig, ScheduledRide, Settlement,
    SosAlert, SupportTicket, Tariff,
)

User = get_user_model()
CATEGORY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _\-]{0,29}$")

CONFIG_FIELDS = {
    "commission_bps": (0, 10_000),
    "cancellation_fee_bps": (0, 10_000),
    "cancellation_fee_cap_kobo": (0, 100_000_000),
    "cancellation_free_window_s": (0, 86_400),
    "no_show_wait_s": (0, 86_400),
    "no_show_fee_kobo": (0, 100_000_000),
    "scheduled_cancel_free_hours": (0, 24 * 30),
    "min_payout_kobo": (0, 100_000_000),
}


def _int(value, lo=0, hi=10**12):
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if lo <= value <= hi else None


def _user_dict(user):
    if user is None:
        return None
    return {"id": user.pk, "username": user.get_username(),
            "email": user.email or "", "is_active": user.is_active,
            "is_staff": bool(user.is_staff or user.is_superuser)}


def ride_dict(ride):
    return {
        "id": ride.pk, "status": ride.status, "category": ride.category,
        "pickup": ride.pickup_label, "destination": ride.destination_label,
        "passenger": _user_dict(ride.passenger),
        "driver": _user_dict(ride.driver),
        "estimated_fare_kobo": ride.estimated_fare_kobo,
        "final_fare_kobo": ride.final_fare_kobo,
        "agreed_fare_kobo": ride.agreed_fare_kobo,
        "bidding_status": ride.bidding_status,
        "created_at": iso(ride.created_at), "updated_at": iso(ride.updated_at),
    }


def driver_dict(profile):
    phone = (RiderProfile.objects.filter(user_id=profile.user_id)
             .values_list("phone", flat=True).first() or "")
    return {
        "id": profile.pk, "user_id": profile.user_id,
        "user": _user_dict(profile.user),
        "full_name": profile.full_name or
        f"{profile.first_name} {profile.last_name}".strip(),
        "phone": phone,
        "review_status": profile.review_status,
        "is_online": profile.is_online,
        "vehicle_make": profile.vehicle_make,
        "vehicle_model": profile.vehicle_model,
        "vehicle_color": profile.vehicle_color,
        "plate_number": profile.plate_number,
        "license_number": profile.license_number,
        # Masked only; never the full NIN, never document URLs.
        "nin_last4": profile.nin[-4:] if profile.nin else "",
        "has_nin_document": bool(profile.nin_document),
        "has_license_photo": bool(profile.license_photo),
        "has_selfie_photo": bool(profile.selfie_photo),
        "created_at": iso(profile.created_at),
        "updated_at": iso(profile.updated_at),
    }


def payout_dict(p):
    return {
        "id": p.pk, "driver_id": p.wallet.driver_id,
        "driver": _user_dict(p.wallet.driver),
        "amount_kobo": p.amount_kobo,
        "wallet_balance_kobo": p.wallet.balance_kobo,
        "bank_name": p.bank_name,
        "bank_account_number": p.bank_account_number,
        "bank_account_name": p.bank_account_name,
        "status": p.status, "review_note": p.review_note,
        "reviewed_by_id": p.reviewed_by_id,
        "created_at": iso(p.created_at), "reviewed_at": iso(p.reviewed_at),
    }


def ticket_dict(t):
    return {
        "id": t.pk, "user": _user_dict(t.user), "ride_id": t.ride_id,
        "category": t.category, "subject": t.subject, "details": t.details,
        "status": t.status, "admin_reply": t.admin_reply,
        "replied_by_id": t.replied_by_id,
        "created_at": iso(t.created_at), "updated_at": iso(t.updated_at),
    }


def tariff_dict(t):
    return {"id": t.pk, "category": t.category, "base_kobo": t.base_kobo,
            "per_km_kobo": t.per_km_kobo, "per_min_kobo": t.per_min_kobo,
            "minimum_kobo": t.minimum_kobo, "is_active": t.is_active,
            "approved_by_id": t.approved_by_id, "updated_at": iso(t.updated_at)}


def config_dict(cfg):
    data = {field: getattr(cfg, field) for field in CONFIG_FIELDS}
    data["updated_at"] = iso(cfg.updated_at)
    return data


def sos_dict(s):
    return {
        "id": s.pk, "ride_id": s.ride_id, "raised_by": _user_dict(s.raised_by),
        "latitude": float(s.latitude) if s.latitude is not None else None,
        "longitude": float(s.longitude) if s.longitude is not None else None,
        "note": s.note, "status": s.status,
        "resolved_by_id": s.resolved_by_id,
        "resolved_at": iso(s.resolved_at), "created_at": iso(s.created_at),
    }


def scheduled_dict(s):
    return {
        "id": s.pk, "passenger": _user_dict(s.passenger),
        "driver": _user_dict(s.driver), "ride_id": s.ride_id,
        "pickup": s.pickup_label, "destination": s.destination_label,
        "category": s.category, "scheduled_for": iso(s.scheduled_for),
        "fare_mode": s.fare_mode,
        "estimated_fare_kobo": s.estimated_fare_kobo,
        "passenger_offer_kobo": s.passenger_offer_kobo,
        "status": s.status, "cancel_fee_kobo": s.cancel_fee_kobo,
        "created_at": iso(s.created_at), "updated_at": iso(s.updated_at),
    }


@require_GET
def overview(request):
    blocked = require_staff(request)
    if blocked:
        return blocked
    rides_by_status = {status: 0 for status, _ in Ride.Status.choices}
    for row in Ride.objects.values("status").annotate(n=Count("id")):
        rides_by_status[row["status"]] = row["n"]
    settled = Settlement.objects.aggregate(
        commission=Sum("commission_kobo"), fare=Sum("fare_kobo"),
        driver_net=Sum("driver_net_kobo"), n=Count("id"))
    pending_payouts = PayoutRequest.objects.filter(status=PayoutRequest.Status.PENDING)
    return ok({
        "users_total": User.objects.count(),
        "passengers": RiderProfile.objects.filter(
            role=RiderProfile.Role.PASSENGER).count(),
        "drivers": RiderProfile.objects.filter(
            role=RiderProfile.Role.DRIVER).count(),
        "drivers_pending_kyc": DriverProfile.objects.filter(
            review_status=DriverProfile.Review.PENDING).count(),
        "drivers_approved": DriverProfile.objects.filter(
            review_status=DriverProfile.Review.APPROVED).count(),
        "drivers_rejected": DriverProfile.objects.filter(
            review_status=DriverProfile.Review.REJECTED).count(),
        "rides_total": Ride.objects.count(),
        "rides_by_status": rides_by_status,
        "scheduled_upcoming": ScheduledRide.objects.filter(
            scheduled_for__gte=timezone.now(),
            status__in=(ScheduledRide.Status.SCHEDULED,
                        ScheduledRide.Status.DRIVER_CLAIMED)).count(),
        "open_sos": SosAlert.objects.filter(status=SosAlert.Status.OPEN).count(),
        "open_support": SupportTicket.objects.filter(
            status=SupportTicket.Status.OPEN).count(),
        "answered_support": SupportTicket.objects.filter(
            status=SupportTicket.Status.ANSWERED).count(),
        "pending_payouts": pending_payouts.count(),
        "pending_payouts_kobo": pending_payouts.aggregate(
            total=Sum("amount_kobo"))["total"] or 0,
        "revenue": {
            "settled_rides": settled["n"] or 0,
            "settled_fare_kobo": settled["fare"] or 0,
            "settled_commission_kobo": settled["commission"] or 0,
            "settled_driver_net_kobo": settled["driver_net"] or 0,
        },
    })


@require_GET
def rides(request):
    blocked = require_staff(request)
    if blocked:
        return blocked
    qs = Ride.objects.select_related("passenger", "driver")
    status = request.GET.get("status", "").strip()
    if status:
        if status not in Ride.Status.values:
            return fail("Unknown ride status.")
        qs = qs.filter(status=status)
    return ok({"rides": [ride_dict(r) for r in qs.order_by("-created_at", "-id")[:100]]})


@require_GET
def drivers(request):
    blocked = require_staff(request)
    if blocked:
        return blocked
    qs = DriverProfile.objects.select_related("user")
    status = request.GET.get("review_status", "").strip()
    if status:
        if status not in DriverProfile.Review.values:
            return fail("Unknown review status.")
        qs = qs.filter(review_status=status)
    # Pending first, then newest.
    profiles = sorted(qs.order_by("-created_at", "-id")[:200],
                      key=lambda p: p.review_status != DriverProfile.Review.PENDING)
    return ok({"drivers": [driver_dict(p) for p in profiles]})


@require_POST
@csrf_protect
def driver_review(request, driver_id):
    """driver_id is the DriverProfile pk (as returned by drivers/)."""
    blocked = require_staff(request)
    if blocked:
        return blocked
    data = body(request)
    if data is None:
        return fail("Expected a small JSON object.")
    decision = str(data.get("decision") or data.get("action") or "").strip().lower()
    if decision in ("approve", "approved"):
        new_status = DriverProfile.Review.APPROVED
    elif decision in ("reject", "rejected"):
        new_status = DriverProfile.Review.REJECTED
    else:
        return fail("Decision must be 'approve' or 'reject'.")
    note = str(data.get("note") or "")[:255]
    with transaction.atomic():
        profile = (DriverProfile.objects.select_for_update()
                   .select_related("user").filter(pk=driver_id).first())
        if profile is None:
            return fail("Driver not found.", 404)
        profile.review_status = new_status
        if new_status != DriverProfile.Review.APPROVED:
            profile.is_online = False
        profile.save(update_fields=["review_status", "is_online", "updated_at"])
    notify(profile.user_id, "kyc",
           "Driver verification approved" if new_status == DriverProfile.Review.APPROVED
           else "Driver verification not approved",
           note or ("You can now go online and accept rides."
                    if new_status == DriverProfile.Review.APPROVED
                    else "Please contact support for the next steps."))
    return ok({"driver": driver_dict(profile)})


@require_GET
def payouts(request):
    blocked = require_staff(request)
    if blocked:
        return blocked
    qs = PayoutRequest.objects.select_related("wallet", "wallet__driver")
    status = request.GET.get("status", "").strip()
    if status:
        if status not in PayoutRequest.Status.values:
            return fail("Unknown payout status.")
        qs = qs.filter(status=status)
    return ok({"payouts": [payout_dict(p)
                           for p in qs.order_by("-created_at", "-id")[:100]]})


@require_POST
@csrf_protect
def payout_review(request, payout_id):
    blocked = require_staff(request)
    if blocked:
        return blocked
    data = body(request)
    if data is None:
        return fail("Expected a small JSON object.")
    decision = str(data.get("decision") or data.get("action") or "").strip().lower()
    if decision not in ("approve", "approved", "reject", "rejected"):
        return fail("Decision must be 'approve' or 'reject'.")
    note = str(data.get("note") or data.get("review_note") or "")[:255]
    with transaction.atomic():
        payout = (PayoutRequest.objects.select_for_update()
                  .select_related("wallet", "wallet__driver")
                  .filter(pk=payout_id).first())
        if payout is None:
            return fail("Payout request not found.", 404)
        if payout.status != PayoutRequest.Status.PENDING:
            return fail("This payout request has already been reviewed.", 409)
        if decision in ("approve", "approved"):
            wallet = payout.wallet
            # Lock the wallet row too before checking/debiting the balance.
            wallet = type(wallet).objects.select_for_update().get(pk=wallet.pk)
            if wallet.balance_kobo < payout.amount_kobo:
                return fail("Driver wallet balance is below the payout amount.", 409)
            ledger(wallet, LedgerEntry.Kind.PAYOUT, -payout.amount_kobo,
                   note=note or f"Payout request #{payout.pk} approved")
            payout.wallet = wallet
            payout.status = PayoutRequest.Status.APPROVED
        else:
            payout.status = PayoutRequest.Status.REJECTED
        payout.reviewed_by = request.user
        payout.review_note = note
        payout.reviewed_at = timezone.now()
        payout.save(update_fields=["status", "reviewed_by", "review_note", "reviewed_at"])
    notify(payout.wallet.driver_id, "payout",
           "Payout approved" if payout.status == PayoutRequest.Status.APPROVED
           else "Payout request rejected",
           note or (f"₦{payout.amount_kobo / 100:,.2f} payout approved for "
                    f"{payout.bank_name}." if payout.status == PayoutRequest.Status.APPROVED
                    else "Please contact support for details."))
    return ok({"payout": payout_dict(payout)})


@require_GET
def support(request):
    blocked = require_staff(request)
    if blocked:
        return blocked
    qs = SupportTicket.objects.select_related("user")
    status = request.GET.get("status", "").strip()
    if status:
        if status not in SupportTicket.Status.values:
            return fail("Unknown support status.")
        qs = qs.filter(status=status)
    return ok({"tickets": [ticket_dict(t)
                           for t in qs.order_by("-created_at", "-id")[:100]]})


@require_POST
@csrf_protect
def support_reply(request, ticket_id):
    blocked = require_staff(request)
    if blocked:
        return blocked
    data = body(request, max_bytes=16384)
    if data is None:
        return fail("Expected a JSON object.")
    reply = str(data.get("reply") or data.get("admin_reply") or "").strip()
    status = str(data.get("status") or "").strip().lower()
    if status and status not in SupportTicket.Status.values:
        return fail("Unknown support status.")
    if not reply and not status:
        return fail("Provide a reply and/or a status.")
    if len(reply) > 4000:
        return fail("Reply is too long.")
    with transaction.atomic():
        ticket = (SupportTicket.objects.select_for_update()
                  .select_related("user").filter(pk=ticket_id).first())
        if ticket is None:
            return fail("Support ticket not found.", 404)
        if reply:
            ticket.admin_reply = reply
            ticket.replied_by = request.user
        ticket.status = status or (SupportTicket.Status.ANSWERED if reply
                                   else ticket.status)
        ticket.save(update_fields=["admin_reply", "replied_by", "status", "updated_at"])
    if reply:
        notify(ticket.user_id, "support", "Support replied to your request",
               reply[:500], ride=ticket.ride)
    return ok({"ticket": ticket_dict(ticket)})


@require_http_methods(["GET", "POST"])
@csrf_protect
def tariffs(request):
    blocked = require_staff(request)
    if blocked:
        return blocked
    if request.method == "GET":
        return ok({"tariffs": [tariff_dict(t)
                               for t in Tariff.objects.order_by("category")]})
    data = body(request)
    if data is None:
        return fail("Expected a small JSON object.")
    category = str(data.get("category") or "").strip()
    if not CATEGORY_RE.match(category):
        return fail("A valid category is required.")
    values = {}
    for field in ("base_kobo", "per_km_kobo", "per_min_kobo", "minimum_kobo"):
        value = _int(data.get(field), 0, 100_000_000)
        if value is None:
            return fail(f"{field} must be a non-negative integer (kobo).")
        values[field] = value
    is_active = data.get("is_active", True)
    if not isinstance(is_active, bool):
        return fail("is_active must be true or false.")
    tariff, created = Tariff.objects.update_or_create(
        category=category,
        defaults={**values, "is_active": is_active, "approved_by": request.user})
    return ok({"tariff": tariff_dict(tariff), "created": created},
              status=201 if created else 200)


@require_http_methods(["GET", "POST"])
@csrf_protect
def config(request):
    blocked = require_staff(request)
    if blocked:
        return blocked
    cfg = PlatformConfig.load()
    if request.method == "GET":
        return ok({"config": config_dict(cfg)})
    data = body(request)
    if data is None or not data:
        return fail("Expected a small JSON object.")
    unknown = set(data) - set(CONFIG_FIELDS)
    if unknown:
        return fail(f"Unknown config field(s): {', '.join(sorted(unknown))}.")
    updates = {}
    for field, value in data.items():
        lo, hi = CONFIG_FIELDS[field]
        parsed = _int(value, lo, hi)
        if parsed is None:
            return fail(f"{field} must be an integer between {lo} and {hi}.")
        updates[field] = parsed
    for field, value in updates.items():
        setattr(cfg, field, value)
    cfg.save(update_fields=[*updates, "updated_at"])
    return ok({"config": config_dict(cfg)})


@require_GET
def sos(request):
    blocked = require_staff(request)
    if blocked:
        return blocked
    qs = SosAlert.objects.select_related("raised_by")
    status = request.GET.get("status", "").strip()
    if status:
        if status not in SosAlert.Status.values:
            return fail("Unknown SOS status.")
        qs = qs.filter(status=status)
    return ok({"sos_alerts": [sos_dict(s)
                              for s in qs.order_by("-created_at", "-id")[:100]]})


@require_POST
@csrf_protect
def sos_resolve(request, sos_id):
    blocked = require_staff(request)
    if blocked:
        return blocked
    with transaction.atomic():
        alert = (SosAlert.objects.select_for_update()
                 .select_related("raised_by").filter(pk=sos_id).first())
        if alert is None:
            return fail("SOS alert not found.", 404)
        if alert.status == SosAlert.Status.OPEN:
            alert.status = SosAlert.Status.RESOLVED
            alert.resolved_by = request.user
            alert.resolved_at = timezone.now()
            alert.save(update_fields=["status", "resolved_by", "resolved_at"])
    return ok({"sos_alert": sos_dict(alert)})


@require_POST
@csrf_protect
def user_suspend(request, user_id):
    """Toggle (or explicitly set) is_active. Never self, never staff."""
    blocked = require_staff(request)
    if blocked:
        return blocked
    data = body(request)
    if data is None:
        return fail("Expected a small JSON object.")
    if user_id == request.user.pk:
        return fail("You cannot suspend your own account.", 403)
    with transaction.atomic():
        target = User.objects.select_for_update().filter(pk=user_id).first()
        if target is None:
            return fail("User not found.", 404)
        if target.is_staff or target.is_superuser:
            return fail("Staff accounts cannot be suspended here.", 403)
        suspend = data.get("suspend")
        if suspend is None:
            suspend = target.is_active  # toggle
        if not isinstance(suspend, bool):
            return fail("suspend must be true or false.")
        target.is_active = not suspend
        target.save(update_fields=["is_active"])
    return ok({"user": _user_dict(target), "suspended": not target.is_active})


@require_GET
def scheduled(request):
    blocked = require_staff(request)
    if blocked:
        return blocked
    qs = ScheduledRide.objects.select_related("passenger", "driver")
    status = request.GET.get("status", "").strip()
    if status:
        if status not in ScheduledRide.Status.values:
            return fail("Unknown scheduled-ride status.")
        qs = qs.filter(status=status)
    return ok({"scheduled_rides": [scheduled_dict(s) for s in
                                   qs.order_by("scheduled_for", "id")[:100]]})


# Aliases for integrator naming flexibility.
admin_overview = overview
admin_rides = rides
admin_drivers = drivers
admin_payouts = payouts
admin_support = support
admin_tariffs = tariffs
admin_config = config
admin_sos = sos
admin_scheduled = scheduled
