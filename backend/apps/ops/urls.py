"""MoveGo ops API routes, mounted at /api/ops/."""
from django.urls import path

from . import api_admin, api_inbox, api_money, api_schedule, api_trip
from .helpers import fail, ok, require_user
from .models import ScheduledRide


def _dispatch(get_view, post_view):
    def view(request, *args, **kwargs):
        if request.method == "GET":
            return get_view(request, *args, **kwargs)
        if request.method == "POST":
            return post_view(request, *args, **kwargs)
        return fail("Method not allowed.", 405)
    return view


def _scheduled_root(request):
    if request.method == "POST":
        return api_schedule.schedule_create(request)
    if request.GET.get("mine") == "driver":
        err = require_user(request)
        if err:
            return err
        rows = (ScheduledRide.objects.filter(driver=request.user)
                .order_by("scheduled_for", "id")[:100])
        return ok({"scheduled_rides": [api_schedule.serialize(s) for s in rows]})
    return api_schedule.schedule_list_mine(request)

urlpatterns = [
    # Driver money + receipts
    path("wallet/", api_money.wallet_view),
    path("wallet/bank/", api_money.bank_update),
    path("wallet/payouts/", _dispatch(api_money.payout_list, api_money.payout_request)),
    path("wallet/payouts/request/", api_money.payout_request),
    path("rides/<int:ride_id>/settle/", api_money.settle_ride),
    path("rides/<int:ride_id>/receipt/", api_money.receipt),
    # Ratings, chat, safety, cancellation
    path("rides/<int:ride_id>/rate/", api_trip.rate_ride),
    path("users/<int:user_id>/ratings/", api_trip.ratings_summary),
    path("rides/<int:ride_id>/chat/", _dispatch(api_trip.chat_list, api_trip.chat_post)),
    path("rides/<int:ride_id>/chat/send/", api_trip.chat_post),
    path("rides/<int:ride_id>/pin/", api_trip.pickup_pin),
    path("rides/<int:ride_id>/pin/verify/", api_trip.pickup_pin_verify),
    path("rides/<int:ride_id>/share/", api_trip.trip_share_create),
    path("share/<str:token>/", api_trip.trip_share_public),
    path("sos/", api_trip.sos_create),
    path("rides/<int:ride_id>/cancel/", api_trip.cancel_ride),
    path("rides/<int:ride_id>/no-show/", api_trip.no_show),
    # Scheduled rides (book ahead, e.g. tomorrow 04:00 Africa/Lagos)
    path("scheduled/", _scheduled_root),
    path("scheduled/create/", api_schedule.schedule_create),
    path("scheduled/board/", api_schedule.driver_board),
    path("scheduled/<int:scheduled_id>/cancel/", api_schedule.schedule_cancel),
    path("scheduled/<int:scheduled_id>/reschedule/", api_schedule.schedule_reschedule),
    path("scheduled/<int:scheduled_id>/claim/", api_schedule.schedule_claim),
    path("scheduled/<int:scheduled_id>/unclaim/", api_schedule.schedule_unclaim),
    path("scheduled/<int:scheduled_id>/activate/", api_schedule.schedule_activate),
    # Notifications, push, support, tariffs
    path("notifications/", api_inbox.notifications_list),
    path("notifications/read/", api_inbox.notifications_read),
    path("device-token/", api_inbox.device_token_register),
    path("push-status/", api_inbox.push_status),
    path("support/", _dispatch(api_inbox.support_list, api_inbox.support_create)),
    path("support/create/", api_inbox.support_create),
    path("tariffs/", api_inbox.tariffs_list),
    path("tariffs/quote/", api_inbox.tariff_quote),
    # Admin / ops console (staff only)
    path("admin/overview/", api_admin.overview),
    path("admin/rides/", api_admin.rides),
    path("admin/drivers/", api_admin.drivers),
    path("admin/drivers/<int:driver_id>/review/", api_admin.driver_review),
    path("admin/payouts/", api_admin.payouts),
    path("admin/payouts/<int:payout_id>/review/", api_admin.payout_review),
    path("admin/support/", api_admin.support),
    path("admin/support/<int:ticket_id>/reply/", api_admin.support_reply),
    path("admin/tariffs/", api_admin.tariffs),
    path("admin/config/", api_admin.config),
    path("admin/sos/", api_admin.sos),
    path("admin/sos/<int:sos_id>/resolve/", api_admin.sos_resolve),
    path("admin/users/<int:user_id>/suspend/", api_admin.user_suspend),
    path("admin/scheduled/", api_admin.scheduled),
]
