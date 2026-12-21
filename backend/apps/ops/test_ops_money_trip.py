"""Tests for ops money/trip APIs (chunk A).

Self-contained URLconf: the integrator wires these views into config/urls;
here they are mounted directly so the tests do not depend on that wiring.
"""
import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import path
from django.utils import timezone

from apps.accounts.models import RiderProfile
from apps.drivers.models import DriverLocation, DriverProfile
from apps.rides.models import Ride, RidePayment

from . import api_money, api_trip
from .models import (
    CancellationRecord, DriverWallet, LedgerEntry, Notification, PayoutRequest,
    PickupPin, PlatformConfig, Rating, Settlement, SosAlert, TripShare,
)

urlpatterns = [
    path("wallet/", api_money.wallet_view),
    path("wallet/bank/", api_money.bank_update),
    path("wallet/payouts/", api_money.payout_list),
    path("wallet/payouts/request/", api_money.payout_request),
    path("rides/<int:ride_id>/settle/", api_money.settle_ride),
    path("rides/<int:ride_id>/receipt/", api_money.receipt),
    path("rides/<int:ride_id>/rate/", api_trip.rate_ride),
    path("users/<int:user_id>/ratings/", api_trip.ratings_summary),
    path("rides/<int:ride_id>/chat/", api_trip.chat_list),
    path("rides/<int:ride_id>/chat/post/", api_trip.chat_post),
    path("rides/<int:ride_id>/pickup-pin/", api_trip.pickup_pin),
    path("rides/<int:ride_id>/pickup-pin/verify/", api_trip.pickup_pin_verify),
    path("rides/<int:ride_id>/share/", api_trip.trip_share_create),
    path("trip/share/<str:token>/", api_trip.trip_share_public),
    path("sos/", api_trip.sos_create),
    path("rides/<int:ride_id>/cancel/", api_trip.cancel_ride),
    path("rides/<int:ride_id>/no-show/", api_trip.no_show),
]

User = get_user_model()


def make_user(username, role="passenger", verified=True, **kwargs):
    user = User.objects.create_user(username=username, password="x", **kwargs)
    RiderProfile.objects.create(user=user, role=role, phone_verified=verified)
    return user


@override_settings(ROOT_URLCONF=__name__)
class OpsMoneyTripTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.passenger = make_user("passenger1")
        self.driver = make_user("driver1", role="driver")
        self.other = make_user("other1")
        self.staff = User.objects.create_user(
            username="staff1", password="x", is_staff=True)
        self.config = PlatformConfig.load()  # 15% commission defaults

    def make_ride(self, status="completed", fare=200_000, driver=None, **kwargs):
        return Ride.objects.create(
            passenger=self.passenger,
            driver=self.driver if driver is None else driver,
            pickup_label="Ikeja", destination_label="Lekki",
            category="economy", status=status,
            agreed_fare_kobo=fare, estimated_fare_kobo=fare, **kwargs)

    def post(self, user, url, payload=None):
        self.client.force_login(user)
        return self.client.post(url, data=json.dumps(payload or {}),
                                content_type="application/json")

    def get(self, user, url):
        if user is not None:
            self.client.force_login(user)
        else:
            self.client.logout()
        return self.client.get(url)

    # ---------------------------------------------------------- settlement

    def test_settle_cash_records_commission_debt(self):
        ride = self.make_ride()  # no payment record -> cash
        response = self.post(self.driver, f"/rides/{ride.pk}/settle/")
        self.assertEqual(response.status_code, 201)
        data = response.json()["settlement"]
        self.assertEqual(data["method"], "cash")
        self.assertEqual(data["fare_kobo"], 200_000)
        self.assertEqual(data["commission_kobo"], 30_000)  # 15%
        self.assertEqual(data["driver_net_kobo"], 170_000)
        wallet = DriverWallet.objects.get(driver=self.driver)
        self.assertEqual(wallet.balance_kobo, -30_000)
        entry = LedgerEntry.objects.get(wallet=wallet)
        self.assertEqual(entry.kind, LedgerEntry.Kind.COMMISSION_DEBT)
        self.assertEqual(entry.amount_kobo, -30_000)
        ride.refresh_from_db()
        self.assertEqual(ride.final_fare_kobo, 200_000)
        self.assertTrue(Notification.objects.filter(
            user=self.driver, kind="settlement").exists())

    def test_settle_paystack_paid_credits_driver_net(self):
        ride = self.make_ride()
        RidePayment.objects.create(
            ride=ride, method="paystack", status="paid", amount_kobo=200_000)
        response = self.post(self.staff, f"/rides/{ride.pk}/settle/")
        self.assertEqual(response.status_code, 201)
        wallet = DriverWallet.objects.get(driver=self.driver)
        self.assertEqual(wallet.balance_kobo, 170_000)
        entry = LedgerEntry.objects.get(wallet=wallet)
        self.assertEqual(entry.kind, LedgerEntry.Kind.TRIP_EARNING)
        self.assertEqual(entry.amount_kobo, 170_000)

    def test_settle_paystack_unpaid_rejected(self):
        ride = self.make_ride()
        RidePayment.objects.create(
            ride=ride, method="paystack", status="pending", amount_kobo=200_000)
        response = self.post(self.driver, f"/rides/{ride.pk}/settle/")
        self.assertEqual(response.status_code, 409)
        self.assertFalse(Settlement.objects.exists())

    def test_settle_is_idempotent(self):
        ride = self.make_ride()
        first = self.post(self.driver, f"/rides/{ride.pk}/settle/")
        second = self.post(self.driver, f"/rides/{ride.pk}/settle/")
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 200)
        self.assertTrue(second.json()["already_settled"])
        self.assertEqual(Settlement.objects.count(), 1)
        self.assertEqual(LedgerEntry.objects.count(), 1)
        wallet = DriverWallet.objects.get(driver=self.driver)
        self.assertEqual(wallet.balance_kobo, -30_000)  # debited once only

    def test_settle_rejects_uncompleted_and_stranger(self):
        ride = self.make_ride(status="started")
        self.assertEqual(
            self.post(self.driver, f"/rides/{ride.pk}/settle/").status_code, 409)
        done = self.make_ride()
        self.assertEqual(
            self.post(self.other, f"/rides/{done.pk}/settle/").status_code, 404)
        self.assertEqual(
            self.post(self.passenger, f"/rides/{done.pk}/settle/").status_code, 404)

    def test_receipt_hides_commission_from_passenger(self):
        ride = self.make_ride()
        self.post(self.driver, f"/rides/{ride.pk}/settle/")
        passenger_view = self.get(self.passenger, f"/rides/{ride.pk}/receipt/")
        self.assertEqual(passenger_view.status_code, 200)
        receipt = passenger_view.json()["receipt"]
        self.assertEqual(receipt["fare_kobo"], 200_000)
        self.assertNotIn("commission_kobo", receipt)
        self.assertEqual(receipt["payment_status"], "not_recorded")
        driver_view = self.get(self.driver, f"/rides/{ride.pk}/receipt/")
        self.assertEqual(driver_view.json()["receipt"]["commission_kobo"], 30_000)
        self.assertEqual(
            self.get(self.other, f"/rides/{ride.pk}/receipt/").status_code, 404)

    # ---------------------------------------------------------- wallet/payout

    def _funded_driver(self, balance=500_000):
        wallet, _ = DriverWallet.objects.get_or_create(driver=self.driver)
        wallet.balance_kobo = balance
        wallet.bank_name = "Test Bank"
        wallet.bank_account_number = "0123456789"
        wallet.bank_account_name = "Driver One"
        wallet.save()
        return wallet

    def test_wallet_view_and_bank_update(self):
        self._funded_driver()
        response = self.get(self.driver, "/wallet/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["balance_kobo"], 500_000)
        self.assertTrue(response.json()["bank"]["complete"])
        self.assertEqual(self.get(self.passenger, "/wallet/").status_code, 403)
        bad = self.post(self.driver, "/wallet/bank/", {
            "bank_name": "Test Bank", "bank_account_number": "123",
            "bank_account_name": "Driver One"})
        self.assertEqual(bad.status_code, 400)
        good = self.post(self.driver, "/wallet/bank/", {
            "bank_name": "Other Bank", "bank_account_number": "9876543210",
            "bank_account_name": "Driver One"})
        self.assertEqual(good.status_code, 200)
        self.assertEqual(good.json()["bank"]["bank_name"], "Other Bank")

    def test_payout_validation_and_no_debit_until_approval(self):
        wallet = self._funded_driver(balance=500_000)
        below_min = self.post(self.driver, "/wallet/payouts/request/",
                              {"amount_kobo": 50_000})  # min is 100_000
        self.assertEqual(below_min.status_code, 400)
        above_balance = self.post(self.driver, "/wallet/payouts/request/",
                                  {"amount_kobo": 600_000})
        self.assertEqual(above_balance.status_code, 400)
        ok_response = self.post(self.driver, "/wallet/payouts/request/",
                                {"amount_kobo": 400_000})
        self.assertEqual(ok_response.status_code, 201)
        wallet.refresh_from_db()
        self.assertEqual(wallet.balance_kobo, 500_000)  # not debited yet
        duplicate = self.post(self.driver, "/wallet/payouts/request/",
                              {"amount_kobo": 200_000})  # pending+new > balance
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(PayoutRequest.objects.count(), 1)
        listing = self.get(self.driver, "/wallet/payouts/")
        self.assertEqual(len(listing.json()["payouts"]), 1)
        self.assertEqual(listing.json()["payouts"][0]["status"], "pending")

    def test_payout_requires_bank_details(self):
        DriverWallet.objects.create(driver=self.driver, balance_kobo=500_000)
        response = self.post(self.driver, "/wallet/payouts/request/",
                             {"amount_kobo": 200_000})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(PayoutRequest.objects.exists())

    # ---------------------------------------------------------- ratings

    def test_rating_flow_duplicate_and_unauthorized(self):
        ride = self.make_ride()
        created = self.post(self.passenger, f"/rides/{ride.pk}/rate/",
                            {"stars": 5, "tags": ["polite"], "comment": "Great"})
        self.assertEqual(created.status_code, 201)
        rating = Rating.objects.get()
        self.assertEqual(rating.ratee_id, self.driver.pk)
        duplicate = self.post(self.passenger, f"/rides/{ride.pk}/rate/",
                              {"stars": 4})
        self.assertEqual(duplicate.status_code, 409)
        stranger = self.post(self.other, f"/rides/{ride.pk}/rate/", {"stars": 1})
        self.assertEqual(stranger.status_code, 404)
        bad_stars = self.post(self.driver, f"/rides/{ride.pk}/rate/", {"stars": 6})
        self.assertEqual(bad_stars.status_code, 400)
        driver_rates = self.post(self.driver, f"/rides/{ride.pk}/rate/",
                                 {"stars": 4})
        self.assertEqual(driver_rates.status_code, 201)
        self.assertEqual(Rating.objects.filter(ratee=self.passenger).count(), 1)
        summary = self.get(self.passenger, f"/users/{self.driver.pk}/ratings/")
        self.assertEqual(summary.json()["average_stars"], 5.0)
        self.assertEqual(summary.json()["distribution"]["5"], 1)

    def test_rating_requires_completed_ride(self):
        ride = self.make_ride(status="started")
        response = self.post(self.passenger, f"/rides/{ride.pk}/rate/",
                             {"stars": 5})
        self.assertEqual(response.status_code, 409)

    # ---------------------------------------------------------- chat

    def test_chat_participants_only_and_read_receipts(self):
        ride = self.make_ride(status="arriving")
        sent = self.post(self.passenger, f"/rides/{ride.pk}/chat/post/",
                         {"body": "I am at the gate"})
        self.assertEqual(sent.status_code, 201)
        self.assertTrue(Notification.objects.filter(
            user=self.driver, kind="chat").exists())
        stranger = self.get(self.other, f"/rides/{ride.pk}/chat/")
        self.assertEqual(stranger.status_code, 404)
        stranger_post = self.post(self.other, f"/rides/{ride.pk}/chat/post/",
                                  {"body": "hello"})
        self.assertEqual(stranger_post.status_code, 404)
        listing = self.get(self.driver, f"/rides/{ride.pk}/chat/")
        messages = listing.json()["messages"]
        self.assertEqual(len(messages), 1)
        self.assertFalse(messages[0]["mine"])
        self.assertIsNotNone(messages[0]["read_at"])  # marked read on list

    def test_chat_closed_before_assignment(self):
        ride = self.make_ride(status="searching", driver=None)
        # driver=None override: make_ride used passenger only
        ride.driver = None
        ride.save(update_fields=["driver"])
        response = self.post(self.passenger, f"/rides/{ride.pk}/chat/post/",
                             {"body": "hi"})
        self.assertEqual(response.status_code, 409)

    # ---------------------------------------------------------- pickup PIN

    def test_pickup_pin_wrong_then_right(self):
        ride = self.make_ride(status="arrived")
        pin_response = self.get(self.passenger, f"/rides/{ride.pk}/pickup-pin/")
        self.assertEqual(pin_response.status_code, 200)
        pin = pin_response.json()["pin"]
        self.assertEqual(len(pin), 4)
        # Driver cannot read the PIN, passenger cannot verify it.
        self.assertEqual(
            self.get(self.driver, f"/rides/{ride.pk}/pickup-pin/").status_code, 404)
        wrong_pin = "0000" if pin != "0000" else "1111"
        wrong = self.post(self.driver, f"/rides/{ride.pk}/pickup-pin/verify/",
                          {"pin": wrong_pin})
        self.assertEqual(wrong.status_code, 400)
        self.assertEqual(wrong.json()["attempts_remaining"], 4)
        right = self.post(self.driver, f"/rides/{ride.pk}/pickup-pin/verify/",
                          {"pin": pin})
        self.assertEqual(right.status_code, 200)
        self.assertTrue(right.json()["verified"])
        self.assertIsNotNone(PickupPin.objects.get(ride=ride).verified_at)
        again = self.post(self.driver, f"/rides/{ride.pk}/pickup-pin/verify/",
                          {"pin": pin})
        self.assertTrue(again.json()["already_verified"])

    def test_pickup_pin_locks_after_five_attempts(self):
        ride = self.make_ride(status="arrived")
        pin = PickupPin.for_ride(ride).pin
        wrong_pin = "0000" if pin != "0000" else "1111"
        for _ in range(5):
            self.post(self.driver, f"/rides/{ride.pk}/pickup-pin/verify/",
                      {"pin": wrong_pin})
        locked = self.post(self.driver, f"/rides/{ride.pk}/pickup-pin/verify/",
                           {"pin": pin})
        self.assertEqual(locked.status_code, 429)

    # ---------------------------------------------------------- trip share

    def test_trip_share_public_no_auth_and_privacy(self):
        ride = self.make_ride(status="started")
        profile = DriverProfile.objects.create(
            user=self.driver, full_name="Driver One", first_name="Driver",
            license_number="LIC1", vehicle_make="Toyota", vehicle_model="Corolla",
            vehicle_color="Black", plate_number="ABC-123XY",
            review_status="approved")
        DriverLocation.objects.create(
            driver=profile, latitude=6.5, longitude=3.3, accuracy_m=10)
        created = self.post(self.passenger, f"/rides/{ride.pk}/share/")
        self.assertEqual(created.status_code, 201)
        token = created.json()["token"]
        public = self.get(None, f"/trip/share/{token}/")  # no auth
        self.assertEqual(public.status_code, 200)
        data = public.json()
        self.assertEqual(data["status"], "started")
        self.assertEqual(data["driver"]["plate_number"], "ABC-123XY")
        self.assertEqual(data["driver_location"]["latitude"], 6.5)
        self.assertNotIn("passenger", data)
        self.assertNotIn("phone", json.dumps(data))

    def test_trip_share_revoked_and_expired(self):
        ride = self.make_ride(status="started")
        revoked = TripShare.objects.create(
            ride=ride, created_by=self.passenger,
            expires_at=timezone.now() + timedelta(hours=6),
            revoked_at=timezone.now())
        self.assertEqual(
            self.get(None, f"/trip/share/{revoked.token}/").status_code, 404)
        expired = TripShare.objects.create(
            ride=ride, created_by=self.passenger,
            expires_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(
            self.get(None, f"/trip/share/{expired.token}/").status_code, 404)

    # ---------------------------------------------------------- SOS

    def test_sos_creates_and_notifies_staff(self):
        ride = self.make_ride(status="started")
        response = self.post(self.passenger, "/sos/", {
            "ride_id": ride.pk, "latitude": 6.5, "longitude": 3.3,
            "note": "Help"})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["staff_notified"], 1)
        alert = SosAlert.objects.get()
        self.assertEqual(alert.ride_id, ride.pk)
        self.assertTrue(Notification.objects.filter(
            user=self.staff, kind="sos").exists())
        stranger = self.post(self.other, "/sos/", {"ride_id": ride.pk})
        self.assertEqual(stranger.status_code, 404)

    # ---------------------------------------------------------- cancellation

    def test_passenger_cancel_searching_is_free(self):
        ride = self.make_ride(status="searching")
        ride.driver = None
        ride.save(update_fields=["driver"])
        response = self.post(self.passenger, f"/rides/{ride.pk}/cancel/",
                             {"reason": "Changed my mind"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["fee_kobo"], 0)
        ride.refresh_from_db()
        self.assertEqual(ride.status, "cancelled")
        self.assertEqual(CancellationRecord.objects.get().fee_kobo, 0)

    def test_passenger_cancel_within_free_window_no_fee(self):
        ride = self.make_ride(status="assigned")  # updated_at = now
        response = self.post(self.passenger, f"/rides/{ride.pk}/cancel/")
        self.assertEqual(response.json()["fee_kobo"], 0)
        self.assertEqual(response.json()["fee_status"], "none")

    def test_passenger_cancel_after_window_fee_recorded_not_charged(self):
        ride = self.make_ride(status="arriving", fare=200_000)
        Ride.objects.filter(pk=ride.pk).update(
            updated_at=timezone.now() - timedelta(seconds=600))
        response = self.post(self.passenger, f"/rides/{ride.pk}/cancel/")
        self.assertEqual(response.status_code, 200)
        # 20% of 200_000 = 40_000, under the 100_000 cap.
        self.assertEqual(response.json()["fee_kobo"], 40_000)
        self.assertEqual(response.json()["fee_status"],
                         "recorded_pending_collection")
        record = CancellationRecord.objects.get()
        self.assertEqual(record.fee_kobo, 40_000)
        self.assertEqual(record.by_role, "passenger")
        ride.refresh_from_db()
        self.assertEqual(ride.status, "cancelled")
        self.assertTrue(Notification.objects.filter(
            user=self.driver, kind="cancellation").exists())

    def test_passenger_cannot_cancel_started_ride(self):
        ride = self.make_ride(status="started")
        response = self.post(self.passenger, f"/rides/{ride.pk}/cancel/")
        self.assertEqual(response.status_code, 409)

    def test_driver_cancel_returns_ride_to_search(self):
        ride = self.make_ride(status="assigned", bidding_status="closed",
                              agreed_at=timezone.now())
        response = self.post(self.driver, f"/rides/{ride.pk}/cancel/",
                             {"reason": "Car trouble"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ride_returned_to_search"])
        ride.refresh_from_db()
        self.assertEqual(ride.status, "searching")
        self.assertIsNone(ride.driver_id)
        self.assertEqual(ride.bidding_status, "open")
        self.assertIsNone(ride.agreed_fare_kobo)
        record = CancellationRecord.objects.get()
        self.assertTrue(record.ride_returned_to_search)
        self.assertEqual(record.by_role, "driver")
        self.assertTrue(Notification.objects.filter(
            user=self.passenger, kind="cancellation").exists())

    def test_no_show_after_wait_records_fee(self):
        ride = self.make_ride(status="arrived")
        too_soon = self.post(self.driver, f"/rides/{ride.pk}/no-show/")
        self.assertEqual(too_soon.status_code, 409)  # must wait no_show_wait_s
        Ride.objects.filter(pk=ride.pk).update(
            updated_at=timezone.now() - timedelta(seconds=600))
        response = self.post(self.driver, f"/rides/{ride.pk}/no-show/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["fee_kobo"], 50_000)
        self.assertEqual(response.json()["fee_status"],
                         "recorded_pending_collection")
        ride.refresh_from_db()
        self.assertEqual(ride.status, "cancelled")
        record = CancellationRecord.objects.get()
        self.assertTrue(record.no_show)
        self.assertEqual(record.fee_kobo, 50_000)

    def test_no_show_requires_arrived_status(self):
        ride = self.make_ride(status="arriving")
        Ride.objects.filter(pk=ride.pk).update(
            updated_at=timezone.now() - timedelta(seconds=600))
        response = self.post(self.driver, f"/rides/{ride.pk}/no-show/")
        self.assertEqual(response.status_code, 409)
