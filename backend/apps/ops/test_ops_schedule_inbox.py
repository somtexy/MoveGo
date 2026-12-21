"""Chunk B tests: scheduled rides + notifications/push + support + tariffs.

Views are called directly (integrator wires urls + INSTALLED_APPS/migration).
"""
import json
import os
from datetime import timedelta
from io import StringIO
from unittest import mock
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.management import call_command
from django.test import RequestFactory, TestCase
from django.utils import timezone

from apps.accounts.models import RiderProfile
from apps.drivers.models import DriverProfile
from apps.rides.models import Ride

from . import api_inbox, api_schedule
from .helpers import notify
from .models import (
    DeviceToken, Notification, PickupPin, ScheduledRide, SupportTicket, Tariff,
)

LAGOS = ZoneInfo("Africa/Lagos")
User = get_user_model()


def make_user(username, role=RiderProfile.Role.PASSENGER, verified=True, staff=False):
    user = User.objects.create_user(username=username, password="test-pass-123")
    if staff:
        user.is_staff = True
        user.save(update_fields=["is_staff"])
    RiderProfile.objects.create(
        user=user, phone=f"+234800{abs(hash(username)) % 10_000_000:07d}",
        phone_verified=verified, role=role)
    return user


def make_driver(username, approved=True):
    user = make_user(username, role=RiderProfile.Role.DRIVER)
    DriverProfile.objects.create(
        user=user, full_name=username, license_number=f"L-{username}",
        vehicle_make="Toyota", vehicle_model="Corolla", vehicle_color="Black",
        plate_number=f"ABC-{username}"[:24],
        review_status=(DriverProfile.Review.APPROVED if approved
                       else DriverProfile.Review.PENDING))
    return user


class OpsChunkBTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.passenger = make_user("schedpassenger")
        self.other = make_user("schedother")
        self.driver = make_driver("scheddriver1")
        self.driver2 = make_driver("scheddriver2")
        self.pending_driver = make_driver("schedpending", approved=False)
        self.staff = make_user("schedstaff", staff=True)
        self.unverified = make_user("schedunverified", verified=False)

    # -- request helpers -------------------------------------------------
    def post(self, view, user, data=None, **kwargs):
        request = self.factory.post(
            "/x/", data=json.dumps(data or {}), content_type="application/json")
        request.user = user
        request._dont_enforce_csrf_checks = True
        return view(request, **kwargs)

    def get(self, view, user, path="/x/"):
        request = self.factory.get(path)
        request.user = user
        return view(request)

    @staticmethod
    def payload(response):
        return json.loads(response.content)

    def create_payload(self, **overrides):
        when = timezone.now() + timedelta(days=1)
        data = {
            "pickup_label": "Ikeja City Mall",
            "destination_label": "Lekki Phase 1",
            "category": "Ride",
            "scheduled_for": when.astimezone(LAGOS).isoformat(),
            "fare_mode": "fixed",
            "distance_m": 10_000,
            "duration_s": 1_200,
        }
        data.update(overrides)
        return data

    def create_scheduled(self, user=None, **overrides):
        response = self.post(api_schedule.schedule_create,
                             user or self.passenger, self.create_payload(**overrides))
        assert response.status_code == 201, response.content
        return ScheduledRide.objects.get(
            pk=self.payload(response)["scheduled_ride"]["id"])

    # -- creation / time validation --------------------------------------
    def test_create_tomorrow_4am_lagos_naive(self):
        tomorrow = (timezone.now().astimezone(LAGOS) + timedelta(days=1)).date()
        scheduled = self.create_scheduled(
            scheduled_for=f"{tomorrow.isoformat()}T04:00:00")
        # 04:00 Africa/Lagos == 03:00 UTC.
        self.assertEqual(scheduled.scheduled_for.astimezone(ZoneInfo("UTC")).hour, 3)
        self.assertEqual(scheduled.scheduled_for.astimezone(LAGOS).hour, 4)
        # Server estimate: Ride 800 + 220*10 + 35*20 = ₦3,700.
        self.assertEqual(scheduled.estimated_fare_kobo, 370_000)
        self.assertTrue(Notification.objects.filter(
            user=self.passenger, kind="scheduled_ride").exists())

    def test_create_rejects_past_too_soon_too_far(self):
        now = timezone.now()
        for when in (now - timedelta(hours=1), now + timedelta(minutes=5),
                     now + timedelta(days=31)):
            response = self.post(api_schedule.schedule_create, self.passenger,
                                 self.create_payload(
                                     scheduled_for=when.astimezone(LAGOS).isoformat()))
            self.assertEqual(response.status_code, 422, when)
        response = self.post(api_schedule.schedule_create, self.passenger,
                             self.create_payload(scheduled_for="not-a-date"))
        self.assertEqual(response.status_code, 400)

    def test_create_validation_and_auth(self):
        anon = self.post(api_schedule.schedule_create, AnonymousUser(),
                         self.create_payload())
        self.assertEqual(anon.status_code, 401)
        self.assertEqual(self.post(api_schedule.schedule_create, self.unverified,
                                   self.create_payload()).status_code, 403)
        self.assertEqual(self.post(api_schedule.schedule_create, self.passenger,
                                   self.create_payload(pickup_label=" ")).status_code, 400)
        self.assertEqual(self.post(api_schedule.schedule_create, self.passenger,
                                   self.create_payload(pickup_latitude=91)).status_code, 400)
        self.assertEqual(self.post(api_schedule.schedule_create, self.passenger,
                                   self.create_payload(category="Helicopter")).status_code, 422)
        # Client-sent fare is ignored; server computes from tariff.
        scheduled = self.create_scheduled(estimated_fare_kobo=1)
        self.assertEqual(scheduled.estimated_fare_kobo, 370_000)

    def test_bidding_offer_required_and_floor(self):
        missing = self.post(api_schedule.schedule_create, self.passenger,
                            self.create_payload(fare_mode="bidding"))
        self.assertEqual(missing.status_code, 422)
        # Estimate ₦3,700 -> floor 60% = ₦2,220.
        low = self.post(api_schedule.schedule_create, self.passenger,
                        self.create_payload(fare_mode="bidding",
                                            passenger_offer_kobo=200_000))
        self.assertEqual(low.status_code, 422)
        self.assertEqual(self.payload(low)["floor_kobo"], 222_000)
        ok = self.create_scheduled(fare_mode="bidding", passenger_offer_kobo=222_000)
        self.assertEqual(ok.passenger_offer_kobo, 222_000)

    # -- cancel / reschedule ---------------------------------------------
    def test_cancel_free_vs_fee_and_cap(self):
        free = self.create_scheduled()
        response = self.post(api_schedule.schedule_cancel, self.passenger, {},
                             scheduled_id=free.pk)
        body = self.payload(response)["scheduled_ride"]
        self.assertEqual(body["cancel_fee_kobo"], 0)
        self.assertTrue(body["free_cancellation"])
        self.assertEqual(body["fee_status"], "none")

        soon = self.create_scheduled()
        ScheduledRide.objects.filter(pk=soon.pk).update(
            scheduled_for=timezone.now() + timedelta(hours=1))
        response = self.post(api_schedule.schedule_cancel, self.passenger, {},
                             scheduled_id=soon.pk)
        body = self.payload(response)["scheduled_ride"]
        # 20% of ₦3,700 = ₦740, under the ₦1,000 cap.
        self.assertEqual(body["cancel_fee_kobo"], 74_000)
        self.assertEqual(body["fee_status"], "recorded_pending_collection")

        pricey = self.create_scheduled()
        ScheduledRide.objects.filter(pk=pricey.pk).update(
            scheduled_for=timezone.now() + timedelta(hours=1),
            estimated_fare_kobo=2_000_000)
        response = self.post(api_schedule.schedule_cancel, self.passenger, {},
                             scheduled_id=pricey.pk)
        self.assertEqual(self.payload(response)["scheduled_ride"]["cancel_fee_kobo"],
                         100_000)  # capped
        # Second cancel / someone else's ride.
        self.assertEqual(self.post(api_schedule.schedule_cancel, self.passenger, {},
                                   scheduled_id=pricey.pk).status_code, 409)
        self.assertEqual(self.post(api_schedule.schedule_cancel, self.other, {},
                                   scheduled_id=free.pk).status_code, 404)

    def test_cancel_notifies_claimed_driver(self):
        scheduled = self.create_scheduled()
        self.post(api_schedule.schedule_claim, self.driver, {}, scheduled_id=scheduled.pk)
        self.post(api_schedule.schedule_cancel, self.passenger, {},
                  scheduled_id=scheduled.pk)
        self.assertTrue(Notification.objects.filter(
            user=self.driver, title__icontains="cancelled").exists())

    def test_reschedule(self):
        scheduled = self.create_scheduled()
        self.post(api_schedule.schedule_claim, self.driver, {}, scheduled_id=scheduled.pk)
        new_time = timezone.now() + timedelta(days=3)
        response = self.post(api_schedule.schedule_reschedule, self.passenger,
                             {"scheduled_for": new_time.astimezone(LAGOS).isoformat()},
                             scheduled_id=scheduled.pk)
        self.assertEqual(response.status_code, 200)
        scheduled.refresh_from_db()
        self.assertAlmostEqual(scheduled.scheduled_for.timestamp(),
                               new_time.timestamp(), delta=2)
        self.assertTrue(Notification.objects.filter(
            user=self.driver, title__icontains="moved").exists())
        past = self.post(api_schedule.schedule_reschedule, self.passenger,
                         {"scheduled_for": (timezone.now() - timedelta(hours=1))
                          .astimezone(LAGOS).isoformat()},
                         scheduled_id=scheduled.pk)
        self.assertEqual(past.status_code, 422)

    # -- driver board / claim / unclaim ----------------------------------
    def test_driver_board_privacy_and_access(self):
        scheduled = self.create_scheduled()
        response = self.get(api_schedule.driver_board, self.driver)
        rows = self.payload(response)["scheduled_rides"]
        self.assertEqual([r["id"] for r in rows], [scheduled.pk])
        self.assertNotIn("passenger_id", rows[0])
        self.assertNotIn("phone", json.dumps(rows[0]).lower())
        self.assertEqual(self.get(api_schedule.driver_board, self.passenger).status_code, 403)
        self.assertEqual(self.get(api_schedule.driver_board,
                                  self.pending_driver).status_code, 403)

    def test_claim_race_second_claim_409_and_own_ride(self):
        scheduled = self.create_scheduled()
        first = self.post(api_schedule.schedule_claim, self.driver, {},
                          scheduled_id=scheduled.pk)
        self.assertEqual(first.status_code, 200)
        second = self.post(api_schedule.schedule_claim, self.driver2, {},
                           scheduled_id=scheduled.pk)
        self.assertEqual(second.status_code, 409)
        scheduled.refresh_from_db()
        self.assertEqual(scheduled.driver_id, self.driver.pk)
        self.assertEqual(scheduled.status, ScheduledRide.Status.DRIVER_CLAIMED)
        self.assertTrue(Notification.objects.filter(
            user=self.passenger, title__icontains="Driver confirmed").exists())
        # Board no longer shows it; a driver cannot claim their own ride.
        self.assertEqual(self.payload(self.get(
            api_schedule.driver_board, self.driver2))["scheduled_rides"], [])
        own = self.create_scheduled(user=self.driver)
        self.assertEqual(self.post(api_schedule.schedule_claim, self.driver, {},
                                   scheduled_id=own.pk).status_code, 403)

    def test_unclaim_window(self):
        scheduled = self.create_scheduled()
        self.post(api_schedule.schedule_claim, self.driver, {}, scheduled_id=scheduled.pk)
        released = self.post(api_schedule.schedule_unclaim, self.driver, {},
                             scheduled_id=scheduled.pk)
        self.assertEqual(released.status_code, 200)
        scheduled.refresh_from_db()
        self.assertEqual(scheduled.status, ScheduledRide.Status.SCHEDULED)
        self.assertIsNone(scheduled.driver_id)
        # Re-claim, move inside 2h: release refused.
        self.post(api_schedule.schedule_claim, self.driver, {}, scheduled_id=scheduled.pk)
        ScheduledRide.objects.filter(pk=scheduled.pk).update(
            scheduled_for=timezone.now() + timedelta(hours=1))
        self.assertEqual(self.post(api_schedule.schedule_unclaim, self.driver, {},
                                   scheduled_id=scheduled.pk).status_code, 409)

    # -- activation --------------------------------------------------------
    def _make_due(self, scheduled, minutes=5):
        ScheduledRide.objects.filter(pk=scheduled.pk).update(
            scheduled_for=timezone.now() + timedelta(minutes=minutes))

    def test_activate_claimed_assigns_ride_and_pin(self):
        scheduled = self.create_scheduled()
        self.post(api_schedule.schedule_claim, self.driver, {}, scheduled_id=scheduled.pk)
        # Not due yet + non-staff refused.
        self.assertEqual(self.post(api_schedule.schedule_activate, self.staff, {},
                                   scheduled_id=scheduled.pk).status_code, 409)
        self._make_due(scheduled)
        self.assertEqual(self.post(api_schedule.schedule_activate, self.passenger, {},
                                   scheduled_id=scheduled.pk).status_code, 403)
        response = self.post(api_schedule.schedule_activate, self.staff, {},
                             scheduled_id=scheduled.pk)
        self.assertEqual(response.status_code, 200, response.content)
        ride = Ride.objects.get(pk=self.payload(response)["ride_id"])
        self.assertEqual(ride.status, Ride.Status.ASSIGNED)
        self.assertEqual(ride.driver_id, self.driver.pk)
        self.assertEqual(ride.estimated_fare_kobo, 370_000)
        self.assertTrue(PickupPin.objects.filter(ride=ride).exists())
        scheduled.refresh_from_db()
        self.assertEqual(scheduled.status, ScheduledRide.Status.ACTIVATED)
        self.assertEqual(scheduled.ride_id, ride.pk)
        # Idempotent: same ride, no duplicate.
        again = self.post(api_schedule.schedule_activate, self.staff, {},
                          scheduled_id=scheduled.pk)
        self.assertEqual(self.payload(again)["ride_id"], ride.pk)
        self.assertEqual(Ride.objects.count(), 1)

    def test_activate_bidding_opens_search(self):
        scheduled = self.create_scheduled(fare_mode="bidding",
                                          passenger_offer_kobo=250_000)
        self._make_due(scheduled)
        response = self.post(api_schedule.schedule_activate, self.staff, {},
                             scheduled_id=scheduled.pk)
        ride = Ride.objects.get(pk=self.payload(response)["ride_id"])
        self.assertEqual(ride.status, Ride.Status.SEARCHING)
        self.assertEqual(ride.bidding_status, Ride.Bidding.OPEN)
        self.assertEqual(ride.passenger_offer_kobo, 250_000)
        self.assertGreater(ride.bidding_expires_at,
                           timezone.now() + timedelta(minutes=9))
        self.assertTrue(PickupPin.objects.filter(ride=ride).exists())

    def test_activate_fixed_unclaimed_searches(self):
        scheduled = self.create_scheduled()
        self._make_due(scheduled)
        ride = api_schedule.activate_due(scheduled)
        self.assertEqual(ride.status, Ride.Status.SEARCHING)
        self.assertEqual(ride.bidding_status, Ride.Bidding.NONE)
        self.assertIsNone(ride.driver_id)

    # -- command -----------------------------------------------------------
    def test_command_reminders_activation_idempotent(self):
        due = self.create_scheduled()
        self._make_due(due, minutes=5)
        soon = self.create_scheduled()
        self._make_due(soon, minutes=50)  # 60-min reminder only
        stale = self.create_scheduled()
        ScheduledRide.objects.filter(pk=stale.pk).update(
            scheduled_for=timezone.now() - timedelta(minutes=31))

        out = StringIO()
        call_command("activate_scheduled_rides", stdout=out)
        self.assertIn("activated=1", out.getvalue())
        self.assertIn("expired=1", out.getvalue())
        due.refresh_from_db(); soon.refresh_from_db(); stale.refresh_from_db()
        self.assertEqual(due.status, ScheduledRide.Status.ACTIVATED)
        self.assertIsNotNone(soon.reminder_60_sent_at)
        self.assertIsNone(soon.reminder_15_sent_at)
        self.assertEqual(stale.status, ScheduledRide.Status.EXPIRED)
        notes = Notification.objects.count()
        rides = Ride.objects.count()

        out = StringIO()
        call_command("activate_scheduled_rides", stdout=out)
        self.assertIn("reminder_60=0", out.getvalue())
        self.assertIn("activated=0", out.getvalue())
        self.assertEqual(Notification.objects.count(), notes)
        self.assertEqual(Ride.objects.count(), rides)

    # -- inbox: notifications / tokens / push ------------------------------
    def test_notifications_list_and_read(self):
        notify(self.passenger.pk, "info", "One", "first")
        notify(self.passenger.pk, "info", "Two", "second")
        notify(self.other.pk, "info", "Not yours", "")
        body = self.payload(self.get(api_inbox.notifications_list, self.passenger))
        self.assertEqual(body["unread_count"], 2)
        self.assertEqual(len(body["notifications"]), 2)
        first_id = body["notifications"][0]["id"]
        read = self.payload(self.post(api_inbox.notifications_read, self.passenger,
                                      {"ids": [first_id]}))
        self.assertEqual((read["updated"], read["unread_count"]), (1, 1))
        read_all = self.payload(self.post(api_inbox.notifications_read,
                                          self.passenger, {"all": True}))
        self.assertEqual(read_all["unread_count"], 0)
        self.assertEqual(self.post(api_inbox.notifications_read, self.passenger,
                                   {"ids": "nope"}).status_code, 400)

    def test_device_token_reassigns_and_push_status_honest(self):
        token = "fcm-token-1234567890"
        created = self.post(api_inbox.device_token_register, self.passenger,
                            {"token": token, "platform": "android"})
        self.assertEqual(created.status_code, 201)
        moved = self.post(api_inbox.device_token_register, self.other,
                          {"token": token, "platform": "ios"})
        self.assertEqual(moved.status_code, 200)
        self.assertEqual(DeviceToken.objects.count(), 1)
        self.assertEqual(DeviceToken.objects.get().user_id, self.other.pk)
        with mock.patch.dict(os.environ, {}, clear=True):
            body = self.payload(self.get(api_inbox.push_status, self.passenger))
        self.assertFalse(body["push_configured"])
        self.assertIsNone(body["provider"])
        with mock.patch.dict(os.environ, {"FCM_SERVER_KEY": "test-key"}):
            body = self.payload(self.get(api_inbox.push_status, self.passenger))
        self.assertTrue(body["push_configured"])

    # -- support -------------------------------------------------------------
    def test_support_trip_linked_validation_and_list(self):
        ride = Ride.objects.create(
            passenger=self.passenger, pickup_label="A", destination_label="B",
            category="Ride", status=Ride.Status.COMPLETED)
        created = self.post(api_inbox.support_create, self.passenger, {
            "category": "trip", "subject": "Driver was late",
            "details": "Waited 20 minutes.", "ride_id": ride.pk})
        self.assertEqual(created.status_code, 201, created.content)
        ticket_id = self.payload(created)["ticket"]["id"]
        # Another passenger cannot attach my trip.
        refused = self.post(api_inbox.support_create, self.other, {
            "category": "trip", "subject": "Not mine", "details": "x",
            "ride_id": ride.pk})
        self.assertEqual(refused.status_code, 404)
        self.assertEqual(self.post(api_inbox.support_create, self.passenger, {
            "category": "trip", "subject": "", "details": "x"}).status_code, 400)
        SupportTicket.objects.filter(pk=ticket_id).update(
            status=SupportTicket.Status.ANSWERED, admin_reply="Sorry about that.")
        body = self.payload(self.get(api_inbox.support_list, self.passenger))
        self.assertEqual(len(body["tickets"]), 1)
        self.assertEqual(body["tickets"][0]["admin_reply"], "Sorry about that.")
        self.assertEqual(body["tickets"][0]["status"], "answered")
        self.assertEqual(self.payload(self.get(
            api_inbox.support_list, self.other))["tickets"], [])

    # -- tariffs ---------------------------------------------------------------
    def test_tariffs_seeded_including_keke_and_quote_math(self):
        body = self.payload(self.get(api_inbox.tariffs_list, self.passenger))
        by_category = {t["category"]: t for t in body["tariffs"]}
        self.assertEqual(set(by_category),
                         {"Ride", "Comfort", "One Click", "Couriers", "Keke"})
        self.assertEqual(by_category["Keke"]["base_naira"], 500)
        self.assertEqual(by_category["Keke"]["minimum_kobo"], 80_000)
        # Keke 10km/20min: 500 + 150*10 + 25*20 = ₦2,500.
        quote = self.payload(self.post(api_inbox.tariff_quote, self.passenger, {
            "category": "Keke", "distance_m": 10_000, "duration_s": 1_200}))
        self.assertEqual(quote["estimated_fare_kobo"], 250_000)
        # Keke short hop hits the ₦800 minimum: 500 + 150 + 125 = 775 -> 800.
        quote = self.payload(self.post(api_inbox.tariff_quote, self.passenger, {
            "category": "Keke", "distance_m": 1_000, "duration_s": 300}))
        self.assertEqual(quote["estimated_fare_kobo"], 80_000)
        self.assertEqual(self.post(api_inbox.tariff_quote, self.passenger, {
            "category": "Helicopter", "distance_m": 1_000,
            "duration_s": 300}).status_code, 422)
        # Operator deactivation is respected; re-seeding does not revive it.
        Tariff.objects.filter(category="Keke").update(is_active=False)
        self.assertEqual(self.post(api_inbox.tariff_quote, self.passenger, {
            "category": "Keke", "distance_m": 1_000,
            "duration_s": 300}).status_code, 422)
        # Operator price edit survives seeding.
        Tariff.objects.filter(category="Ride").update(base_kobo=90_000)
        api_inbox.seed_tariffs()
        self.assertEqual(Tariff.objects.get(category="Ride").base_kobo, 90_000)

    def test_list_mine(self):
        mine = self.create_scheduled()
        self.create_scheduled(user=self.other)
        body = self.payload(self.get(api_schedule.schedule_list_mine, self.passenger))
        self.assertEqual([r["id"] for r in body["scheduled_rides"]], [mine.pk])
        body = self.payload(self.get(api_schedule.schedule_list_mine, self.passenger,
                                     path="/x/?status=cancelled"))
        self.assertEqual(body["scheduled_rides"], [])
