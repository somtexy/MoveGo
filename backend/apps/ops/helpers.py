"""Shared helpers for ops APIs: auth, JSON, notifications, push, money."""
import json
import os
import urllib.request

from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_protect  # noqa: F401  (re-export)

from apps.accounts.models import RiderProfile
from .models import DeviceToken, DriverWallet, LedgerEntry, Notification


def fail(msg, status=400):
    return JsonResponse({"error": msg}, status=status,
                        headers={"Cache-Control": "no-store"})


def ok(data, status=200):
    return JsonResponse(data, status=status, headers={"Cache-Control": "no-store"})


def body(request, max_bytes=8192):
    if request.content_type != "application/json" or len(request.body) > max_bytes:
        return None
    try:
        data = json.loads(request.body or b"{}")
    except (ValueError, UnicodeError):
        return None
    return data if isinstance(data, dict) else None


def require_user(request):
    if not request.user.is_authenticated:
        return fail("Authentication required.", 401)
    if not RiderProfile.objects.filter(user=request.user, phone_verified=True).exists():
        return fail("Verified account required.", 403)
    return None


def require_staff(request):
    if not request.user.is_authenticated:
        return fail("Authentication required.", 401)
    if not (request.user.is_staff or request.user.is_superuser):
        return fail("Staff account required.", 403)
    return None


def is_driver(user):
    return RiderProfile.objects.filter(
        user=user, role=RiderProfile.Role.DRIVER, phone_verified=True).exists()


def notify(user_id, kind, title, body_text="", ride=None):
    """Real in-app notification record + best-effort FCM push."""
    note = Notification.objects.create(
        user_id=user_id, kind=kind, title=title, body=body_text, ride=ride)
    push_to_user(user_id, title, body_text)
    return note


def push_configured():
    return bool(os.environ.get("FCM_SERVER_KEY") or os.environ.get("FCM_ACCESS_TOKEN"))


def push_to_user(user_id, title, body_text=""):
    """FCM-ready: sends when FCM_SERVER_KEY is set; honest no-op otherwise.

    Returns number of tokens attempted (0 when push is not configured).
    """
    key = os.environ.get("FCM_SERVER_KEY")
    if not key:
        return 0
    tokens = list(DeviceToken.objects.filter(user_id=user_id)
                  .values_list("token", flat=True)[:20])
    sent = 0
    for token in tokens:
        payload = json.dumps({
            "to": token,
            "notification": {"title": title, "body": body_text},
            "priority": "high",
        }).encode()
        req = urllib.request.Request(
            "https://fcm.googleapis.com/fcm/send", data=payload,
            headers={"Content-Type": "application/json",
                     "Authorization": f"key={key}"})
        try:
            urllib.request.urlopen(req, timeout=5)  # noqa: S310 (fixed FCM host)
            sent += 1
        except Exception:
            continue
    return sent


def wallet_for(driver_id):
    wallet, _ = DriverWallet.objects.get_or_create(driver_id=driver_id)
    return wallet


def ledger(wallet, kind, amount_kobo, ride=None, note=""):
    """Apply a signed amount to a wallet and record it. Caller holds txn."""
    wallet.balance_kobo += amount_kobo
    wallet.save(update_fields=["balance_kobo", "updated_at"])
    return LedgerEntry.objects.create(
        wallet=wallet, kind=kind, amount_kobo=amount_kobo,
        balance_after_kobo=wallet.balance_kobo, ride=ride, note=note)


def naira(kobo):
    return None if kobo is None else round(kobo / 100, 2)


def iso(dt):
    return dt.astimezone(timezone.get_current_timezone()).isoformat() if dt else None
