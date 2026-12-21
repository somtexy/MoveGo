"""Admin/ops console API tests. Views called directly (URL wiring is the
integrator's); requires apps.ops in INSTALLED_APPS."""
import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.utils import timezone

from apps.accounts.models import RiderProfile
from apps.drivers.models import DriverProfile
from apps.rides.models import Ride

from . import api_admin
from .models import (
    DriverWallet, LedgerEntry, Notification, PayoutRequest, PlatformConfig,
    ScheduledRide, Settlement, SosAlert, SupportTicket, Tariff,
)

User = get_user_model()


class AdminApiTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.staff = User.objects.create_user("ops", password="x", is_staff=True)
        self.passenger = User.objects.create_user("rider", password="x")
        RiderProfile.objects.create(user=self.passenger, phone_verified=True)
        self.driver_user = User.objects.create_user("driver1", password="x")
        RiderProfile.objects.create(
            user=self.driver_user, role=RiderProfile.Role.DRIVER,
            phone="+2348000000000", phone_verified=True)
        self.profile = DriverProfile.objects.create(
            user=self.driver_user, full_name="Test Driver", nin="12345678901",
            license_number="LIC-1", vehicle_make="Toyota", vehicle_model="Corolla",
            vehicle_color="Silver", plate_number="ABC-123XY")
        self.ride = Ride.objects.create(
            passenger=self.passenger, driver=self.driver_user,
            pickup_label="Ikeja", destination_label="Lekki", category="Ride",
            status=Ride.Status.COMPLETED, final_fare_kobo=500_000)
        Settlement.objects.create(ride=self.ride, fare_kobo=500_000,
                                  commission_kobo=75_000, driver_net_kobo=425_000,
                                  method="paystack")
        self.wallet = DriverWallet.objects.create(
            driver=self.driver_user, balance_kobo=425_000,
            bank_name="Test Bank", bank_account_number="0123456789",
            bank_account_name="Test Driver")
        self.payout = PayoutRequest.objects.create(
            wallet=self.wallet, amount_kobo=200_000, bank_name="Test Bank",
            bank_account_number="0123456789", bank_account_name="Test Driver")
        self.ticket = SupportTicket.objects.create(
            user=self.passenger, ride=self.ride, category="Payment question",
            subject="Fare question", details="Why was I charged this amount?")
        SosAlert.objects.create(raised_by=self.passenger, ride=self.ride)
        ScheduledRide.objects.create(
            passenger=self.passenger, pickup_label="Ikeja",
            destination_label="Airport", category="Ride",
            scheduled_for=timezone.now() + timedelta(days=1))

    def call(self, view, user, method="get", data=None, *args):
        if method == "get":
            request = self.factory.get("/")
        else:
            request = self.factory.post(
                "/", data=json.dumps(data or {}), content_type="application/json")
        request.user = user
        request._dont_enforce_csrf_checks = True
        response = view(request, *args)
        return response.status_code, json.loads(response.content)

    def test_non_staff_forbidden_everywhere(self):
        for view, args in [(api_admin.overview, ()), (api_admin.rides, ()),
                           (api_admin.drivers, ()), (api_admin.payouts, ()),
                           (api_admin.support, ()), (api_admin.tariffs, ()),
                           (api_admin.config, ()), (api_admin.sos, ()),
                           (api_admin.scheduled, ())]:
            status, _ = self.call(view, self.passenger, "get", None, *args)
            self.assertEqual(status, 403, view.__name__)
        status, _ = self.call(api_admin.driver_review, self.passenger, "post",
                              {"decision": "approve"}, self.profile.pk)
        self.assertEqual(status, 403)
        status, _ = self.call(api_admin.payout_review, self.passenger, "post",
                              {"decision": "approve"}, self.payout.pk)
        self.assertEqual(status, 403)

    def test_overview_counts(self):
        status, data = self.call(api_admin.overview, self.staff)
        self.assertEqual(status, 200)
        self.assertEqual(data["users_total"], 3)
        self.assertEqual(data["drivers_pending_kyc"], 1)
        self.assertEqual(data["rides_by_status"]["completed"], 1)
        self.assertEqual(data["scheduled_upcoming"], 1)
        self.assertEqual(data["open_sos"], 1)
        self.assertEqual(data["open_support"], 1)
        self.assertEqual(data["pending_payouts"], 1)
        self.assertEqual(data["pending_payouts_kobo"], 200_000)
        self.assertEqual(data["revenue"]["settled_commission_kobo"], 75_000)

    def test_drivers_queue_hides_documents_and_full_nin(self):
        status, data = self.call(api_admin.drivers, self.staff)
        self.assertEqual(status, 200)
        driver = data["drivers"][0]
        self.assertEqual(driver["review_status"], "pending")
        self.assertEqual(driver["plate_number"], "ABC-123XY")
        self.assertEqual(driver["nin_last4"], "8901")
        self.assertNotIn("nin", driver)
        self.assertFalse(any("document" in k and "url" in k for k in driver))

    def test_kyc_approve_and_reject(self):
        status, data = self.call(api_admin.driver_review, self.staff, "post",
                                 {"decision": "approve"}, self.profile.pk)
        self.assertEqual(status, 200)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.review_status, "approved")
        self.assertTrue(Notification.objects.filter(
            user=self.driver_user, kind="kyc").exists())
        status, _ = self.call(api_admin.driver_review, self.staff, "post",
                              {"decision": "reject", "note": "Blurry licence"},
                              self.profile.pk)
        self.assertEqual(status, 200)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.review_status, "rejected")
        self.assertFalse(self.profile.is_online)

    def test_payout_approve_debits_wallet_once(self):
        status, data = self.call(api_admin.payout_review, self.staff, "post",
                                 {"decision": "approve"}, self.payout.pk)
        self.assertEqual(status, 200)
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.balance_kobo, 225_000)
        entry = LedgerEntry.objects.get(wallet=self.wallet)
        self.assertEqual(entry.kind, LedgerEntry.Kind.PAYOUT)
        self.assertEqual(entry.amount_kobo, -200_000)
        self.assertEqual(entry.balance_after_kobo, 225_000)
        # Second review is a conflict and does not debit again.
        status, _ = self.call(api_admin.payout_review, self.staff, "post",
                              {"decision": "approve"}, self.payout.pk)
        self.assertEqual(status, 409)
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.balance_kobo, 225_000)

    def test_payout_reject_does_not_debit(self):
        status, data = self.call(api_admin.payout_review, self.staff, "post",
                                 {"decision": "reject", "note": "Name mismatch"},
                                 self.payout.pk)
        self.assertEqual(status, 200)
        self.assertEqual(data["payout"]["status"], "rejected")
        self.assertEqual(data["payout"]["review_note"], "Name mismatch")
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.balance_kobo, 425_000)
        self.assertFalse(LedgerEntry.objects.filter(wallet=self.wallet).exists())

    def test_payout_approve_insufficient_balance(self):
        big = PayoutRequest.objects.create(
            wallet=self.wallet, amount_kobo=999_999, bank_name="Test Bank",
            bank_account_number="0123456789", bank_account_name="Test Driver")
        status, _ = self.call(api_admin.payout_review, self.staff, "post",
                              {"decision": "approve"}, big.pk)
        self.assertEqual(status, 409)
        big.refresh_from_db()
        self.assertEqual(big.status, "pending")

    def test_support_reply_notifies_user(self):
        status, data = self.call(api_admin.support_reply, self.staff, "post",
                                 {"reply": "We have refunded the difference."},
                                 self.ticket.pk)
        self.assertEqual(status, 200)
        self.assertEqual(data["ticket"]["status"], "answered")
        note = Notification.objects.get(user=self.passenger, kind="support")
        self.assertIn("refunded", note.body)
        status, data = self.call(api_admin.support_reply, self.staff, "post",
                                 {"status": "closed"}, self.ticket.pk)
        self.assertEqual(data["ticket"]["status"], "closed")

    def test_tariff_upsert(self):
        payload = {"category": "Ride", "base_kobo": 80_000,
                   "per_km_kobo": 22_000, "per_min_kobo": 3_500,
                   "minimum_kobo": 120_000}
        status, data = self.call(api_admin.tariffs, self.staff, "post", payload)
        self.assertEqual(status, 201)
        self.assertTrue(data["created"])
        payload["base_kobo"] = 90_000
        status, data = self.call(api_admin.tariffs, self.staff, "post", payload)
        self.assertEqual(status, 200)
        self.assertFalse(data["created"])
        self.assertEqual(Tariff.objects.count(), 1)
        self.assertEqual(Tariff.objects.get().base_kobo, 90_000)
        self.assertEqual(Tariff.objects.get().approved_by, self.staff)
        status, _ = self.call(api_admin.tariffs, self.staff, "post",
                              {**payload, "base_kobo": -1})
        self.assertEqual(status, 400)

    def test_config_update_and_validation(self):
        status, data = self.call(api_admin.config, self.staff)
        self.assertEqual(data["config"]["commission_bps"], 1500)
        status, data = self.call(api_admin.config, self.staff, "post",
                                 {"commission_bps": 1200, "min_payout_kobo": 50_000})
        self.assertEqual(status, 200)
        self.assertEqual(data["config"]["commission_bps"], 1200)
        self.assertEqual(PlatformConfig.load().min_payout_kobo, 50_000)
        status, _ = self.call(api_admin.config, self.staff, "post",
                              {"commission_bps": 99_999})
        self.assertEqual(status, 400)
        status, _ = self.call(api_admin.config, self.staff, "post",
                              {"unknown_field": 1})
        self.assertEqual(status, 400)

    def test_sos_resolve_and_user_suspend_guards(self):
        alert = SosAlert.objects.get()
        status, data = self.call(api_admin.sos_resolve, self.staff, "post", {}, alert.pk)
        self.assertEqual(status, 200)
        self.assertEqual(data["sos_alert"]["status"], "resolved")

        status, data = self.call(api_admin.user_suspend, self.staff, "post",
                                 {"suspend": True}, self.passenger.pk)
        self.assertEqual(status, 200)
        self.passenger.refresh_from_db()
        self.assertFalse(self.passenger.is_active)
        # Cannot suspend self or another staff account.
        status, _ = self.call(api_admin.user_suspend, self.staff, "post",
                              {"suspend": True}, self.staff.pk)
        self.assertEqual(status, 403)
        other_staff = User.objects.create_user("ops2", is_staff=True)
        status, _ = self.call(api_admin.user_suspend, self.staff, "post",
                              {"suspend": True}, other_staff.pk)
        self.assertEqual(status, 403)

    def test_rides_status_filter(self):
        status, data = self.call(api_admin.rides, self.staff)
        self.assertEqual(len(data["rides"]), 1)
        request = self.factory.get("/?status=cancelled")
        request.user = self.staff
        response = api_admin.rides(request)
        self.assertEqual(json.loads(response.content)["rides"], [])
