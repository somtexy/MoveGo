"""MoveGo driver money APIs: wallet, bank details, payouts, settlement, receipt.

Money is integer kobo, server-owned. Settlement is idempotent (one
Settlement per ride): cash trips record commission debt against the driver,
paid Paystack trips credit fare-minus-commission. Payout requests do NOT
debit the wallet; debit happens when an admin approves (ops console).
"""
from datetime import timedelta

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_GET, require_POST

from apps.rides.models import Ride

from .helpers import body, fail, is_driver, iso, ledger, notify, ok, require_user, wallet_for
from .models import DriverWallet, LedgerEntry, PayoutRequest, PlatformConfig, Settlement

EARNING_KINDS = (LedgerEntry.Kind.TRIP_EARNING, LedgerEntry.Kind.CANCELLATION_FEE)


def _is_staff(user):
    return user.is_authenticated and (user.is_staff or user.is_superuser)


def _require_driver(request):
    blocked = require_user(request)
    if blocked is not None:
        return blocked
    if not is_driver(request.user):
        return fail("Driver account required.", 403)
    return None


def _entry_data(entry):
    return {
        "id": entry.pk,
        "kind": entry.kind,
        "amount_kobo": entry.amount_kobo,
        "balance_after_kobo": entry.balance_after_kobo,
        "ride_id": entry.ride_id,
        "note": entry.note,
        "created_at": iso(entry.created_at),
    }


def _payout_data(payout):
    return {
        "id": payout.pk,
        "amount_kobo": payout.amount_kobo,
        "bank_name": payout.bank_name,
        "bank_account_number": payout.bank_account_number,
        "bank_account_name": payout.bank_account_name,
        "status": payout.status,
        "review_note": payout.review_note,
        "created_at": iso(payout.created_at),
        "reviewed_at": iso(payout.reviewed_at),
    }


def _earnings_since(wallet, since=None):
    qs = wallet.entries.filter(kind__in=EARNING_KINDS, amount_kobo__gt=0)
    if since is not None:
        qs = qs.filter(created_at__gte=since)
    return qs.aggregate(total=Sum("amount_kobo"))["total"] or 0


@require_GET
def wallet_view(request):
    blocked = _require_driver(request)
    if blocked is not None:
        return blocked
    wallet = wallet_for(request.user.pk)
    local_now = timezone.localtime(timezone.now())
    today_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = today_start - timedelta(days=local_now.weekday())  # Monday
    pending = wallet.payouts.filter(status=PayoutRequest.Status.PENDING).aggregate(
        total=Sum("amount_kobo"))["total"] or 0
    return ok({
        "balance_kobo": wallet.balance_kobo,
        "pending_payout_kobo": pending,
        "available_kobo": wallet.balance_kobo - pending,
        "min_payout_kobo": PlatformConfig.load().min_payout_kobo,
        "bank": {
            "bank_name": wallet.bank_name,
            "bank_account_number": wallet.bank_account_number,
            "bank_account_name": wallet.bank_account_name,
            "complete": bool(wallet.bank_name and wallet.bank_account_number
                             and wallet.bank_account_name),
        },
        "earnings": {
            "today_kobo": _earnings_since(wallet, today_start),
            "week_kobo": _earnings_since(wallet, week_start),
            "total_kobo": _earnings_since(wallet),
        },
        "ledger": [_entry_data(e) for e in wallet.entries.all()[:50]],
    })


@require_POST
@csrf_protect
def bank_update(request):
    blocked = _require_driver(request)
    if blocked is not None:
        return blocked
    data = body(request)
    if data is None:
        return fail("Expected JSON.")
    bank_name = str(data.get("bank_name") or "").strip()
    account_number = str(data.get("bank_account_number") or "").strip().replace(" ", "")
    account_name = str(data.get("bank_account_name") or "").strip()
    if not (2 <= len(bank_name) <= 80):
        return fail("Enter your bank name.")
    if not (account_number.isdigit() and len(account_number) == 10):
        return fail("Bank account number must be 10 digits.")
    if not (2 <= len(account_name) <= 120):
        return fail("Enter the account name exactly as it is at the bank.")
    wallet = wallet_for(request.user.pk)
    wallet.bank_name = bank_name
    wallet.bank_account_number = account_number
    wallet.bank_account_name = account_name
    wallet.save(update_fields=["bank_name", "bank_account_number",
                               "bank_account_name", "updated_at"])
    return ok({"bank": {
        "bank_name": wallet.bank_name,
        "bank_account_number": wallet.bank_account_number,
        "bank_account_name": wallet.bank_account_name,
        "complete": True,
    }})


@require_POST
@csrf_protect
def payout_request(request):
    blocked = _require_driver(request)
    if blocked is not None:
        return blocked
    data = body(request)
    if data is None:
        return fail("Expected JSON.")
    amount = data.get("amount_kobo")
    if isinstance(amount, bool) or not isinstance(amount, int):
        return fail("amount_kobo must be an integer number of kobo.")
    config = PlatformConfig.load()
    if amount < config.min_payout_kobo:
        return fail(f"Minimum payout is {config.min_payout_kobo} kobo.")
    with transaction.atomic():
        wallet = DriverWallet.objects.select_for_update().filter(
            driver_id=request.user.pk).first()
        if wallet is None:
            wallet = wallet_for(request.user.pk)
            wallet = DriverWallet.objects.select_for_update().get(pk=wallet.pk)
        if not (wallet.bank_name and wallet.bank_account_number
                and wallet.bank_account_name):
            return fail("Add your bank details before requesting a payout.")
        if amount > wallet.balance_kobo:
            return fail("Amount exceeds your wallet balance.")
        pending = wallet.payouts.filter(status=PayoutRequest.Status.PENDING).aggregate(
            total=Sum("amount_kobo"))["total"] or 0
        if pending + amount > wallet.balance_kobo:
            return fail("Pending payout requests already cover your balance.", 409)
        payout = PayoutRequest.objects.create(
            wallet=wallet, amount_kobo=amount,
            bank_name=wallet.bank_name,
            bank_account_number=wallet.bank_account_number,
            bank_account_name=wallet.bank_account_name)
    # No debit here: the wallet is debited only when an admin approves.
    return ok({
        "payout": _payout_data(payout),
        "balance_kobo": wallet.balance_kobo,
        "note": "Payout requested. Your balance is debited when MoveGo approves and pays it.",
    }, status=201)


@require_GET
def payout_list(request):
    blocked = _require_driver(request)
    if blocked is not None:
        return blocked
    wallet = wallet_for(request.user.pk)
    payouts = wallet.payouts.order_by("-created_at", "-id")[:50]
    return ok({"payouts": [_payout_data(p) for p in payouts]})


def _settlement_data(settlement, balance_kobo=None):
    data = {
        "ride_id": settlement.ride_id,
        "fare_kobo": settlement.fare_kobo,
        "commission_kobo": settlement.commission_kobo,
        "driver_net_kobo": settlement.driver_net_kobo,
        "method": settlement.method,
        "settled_at": iso(settlement.created_at),
    }
    if balance_kobo is not None:
        data["wallet_balance_kobo"] = balance_kobo
    return data


@require_POST
@csrf_protect
def settle_ride(request, ride_id):
    """Settle one completed ride into the driver's wallet. Idempotent."""
    if not request.user.is_authenticated:
        return fail("Authentication required.", 401)
    staff = _is_staff(request.user)
    if not staff:
        blocked = require_user(request)
        if blocked is not None:
            return blocked
    with transaction.atomic():
        ride = Ride.objects.select_for_update().filter(pk=ride_id).first()
        if ride is None or (not staff and ride.driver_id != request.user.pk):
            return fail("Ride not found.", 404)
        existing = Settlement.objects.filter(ride=ride).first()
        if existing is not None:
            wallet = wallet_for(ride.driver_id)
            return ok({"settlement": _settlement_data(existing, wallet.balance_kobo),
                       "already_settled": True})
        if ride.status != Ride.Status.COMPLETED:
            return fail("Only a completed ride can be settled.", 409)
        if ride.driver_id is None:
            return fail("Ride has no driver to settle.", 409)
        fare = ride.agreed_fare_kobo or ride.final_fare_kobo or ride.estimated_fare_kobo
        if not fare:
            return fail("Ride has no fare to settle.", 409)
        payment = getattr(ride, "payment", None)
        method = payment.method if payment is not None else "cash"
        if method == "paystack" and payment.status != "paid":
            return fail("Online payment is not confirmed paid yet.", 409)
        config = PlatformConfig.load()
        commission = fare * config.commission_bps // 10000
        driver_net = fare - commission
        settlement = Settlement.objects.create(
            ride=ride, fare_kobo=fare, commission_kobo=commission,
            driver_net_kobo=driver_net, method=method)
        wallet = wallet_for(ride.driver_id)
        wallet = DriverWallet.objects.select_for_update().get(pk=wallet.pk)
        if method == "paystack":
            if driver_net:
                ledger(wallet, LedgerEntry.Kind.TRIP_EARNING, driver_net, ride=ride,
                       note="Trip earning (online payment, after commission)")
        else:
            if commission:
                ledger(wallet, LedgerEntry.Kind.COMMISSION_DEBT, -commission, ride=ride,
                       note="Commission owed on cash trip")
        ride.final_fare_kobo = fare
        ride.save(update_fields=["final_fare_kobo", "updated_at"])
        balance = wallet.balance_kobo
    notify(ride.driver_id, "settlement", "Trip settled",
           f"Fare {fare} kobo via {method}; commission {commission} kobo.",
           ride=ride)
    return ok({"settlement": _settlement_data(settlement, balance),
               "already_settled": False}, status=201)


@require_GET
def receipt(request, ride_id):
    if not request.user.is_authenticated:
        return fail("Authentication required.", 401)
    staff = _is_staff(request.user)
    if not staff:
        blocked = require_user(request)
        if blocked is not None:
            return blocked
    ride = Ride.objects.filter(pk=ride_id).first()
    if ride is None or (not staff and request.user.pk not in
                        (ride.passenger_id, ride.driver_id)):
        return fail("Ride not found.", 404)
    fare = ride.final_fare_kobo or ride.agreed_fare_kobo or ride.estimated_fare_kobo
    payment = getattr(ride, "payment", None)
    settlement = Settlement.objects.filter(ride=ride).first()
    data = {
        "ride_id": ride.pk,
        "status": ride.status,
        "category": ride.category,
        "pickup": ride.pickup_label,
        "destination": ride.destination_label,
        "fare_kobo": fare,
        "payment_method": payment.method if payment is not None else None,
        # Honest status: no payment record means nothing was recorded, not "paid".
        "payment_status": payment.status if payment is not None else "not_recorded",
        "settled": settlement is not None,
        "created_at": iso(ride.created_at),
        "updated_at": iso(ride.updated_at),
    }
    if staff or request.user.pk == ride.driver_id:
        data["commission_kobo"] = settlement.commission_kobo if settlement else None
        data["driver_net_kobo"] = settlement.driver_net_kobo if settlement else None
    return ok({"receipt": data})
