import json
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from apps.accounts.models import RiderProfile
from apps.drivers.models import DriverProfile, DriverLocation
from .models import Ride
from .bid_models import RideBid


class BiddingTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.p = User.objects.create_user(username='bidpassenger', password='x')
        RiderProfile.objects.create(user=self.p, phone='+2348002000001', phone_verified=True,
                                    role=RiderProfile.Role.PASSENGER)
        self.other = User.objects.create_user(username='bidother', password='x')
        RiderProfile.objects.create(user=self.other, phone='+2348002000002', phone_verified=True,
                                    role=RiderProfile.Role.PASSENGER)
        # Suggested fare ₦2,000 -> floor max(₦500, 60%) = ₦1,200, cap ₦4,000.
        self.ride = Ride.objects.create(
            passenger=self.p, pickup_label='Abuja pickup', destination_label='Abuja drop',
            pickup_latitude=9.0765, pickup_longitude=7.3986, category='Ride',
            status=Ride.Status.REQUESTED, estimated_fare_kobo=200000)
        self.open_url = f'/api/bidding/rides/{self.ride.pk}/open/'

    def create_driver(self, idx, lat=9.077):
        u = get_user_model().objects.create_user(username=f'biddriver{idx}', password='x')
        RiderProfile.objects.create(user=u, phone=f'+2348002001{idx:03}', phone_verified=True,
                                    role=RiderProfile.Role.DRIVER)
        d = DriverProfile.objects.create(
            user=u, full_name=f'Driver {idx}', license_number=f'L{idx}', vehicle_make='Toyota',
            vehicle_model='Corolla', vehicle_color='Black', plate_number=f'ABC{idx}',
            review_status=DriverProfile.Review.APPROVED, is_online=True)
        DriverLocation.objects.create(driver=d, latitude=lat, longitude=7.399, accuracy_m=10)
        return u

    def post(self, url, data):
        return self.client.post(url, json.dumps(data), content_type='application/json')

    def open_bidding(self, offer=150000):
        self.client.force_login(self.p)
        r = self.post(self.open_url, {'offer_kobo': offer})
        assert r.status_code == 201, r.content
        return r

    def test_floor_and_cap_and_ownership(self):
        self.assertEqual(self.post(self.open_url, {'offer_kobo': 150000}).status_code, 401)
        self.client.force_login(self.other)
        self.assertEqual(self.post(self.open_url, {'offer_kobo': 150000}).status_code, 404)
        self.client.force_login(self.p)
        r = self.post(self.open_url, {'offer_kobo': 100000})  # ₦1,000 < ₦1,200 floor
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()['floor_kobo'], 120000)
        self.assertEqual(self.post(self.open_url, {'offer_kobo': 999999}).status_code, 422)
        self.assertEqual(self.post(self.open_url, {'offer_kobo': '1500'}).status_code, 400)

    def test_driver_accept_locks_passenger_price_and_final_fare(self):
        driver = self.create_driver(1)
        self.open_bidding(150000)
        self.client.force_login(driver)
        open_rides = self.client.get('/api/bidding/driver/open/').json()['rides']
        self.assertEqual(len(open_rides), 1)
        self.assertEqual(open_rides[0]['passenger_offer_kobo'], 150000)
        r = self.post(f'/api/bidding/driver/rides/{self.ride.pk}/respond/', {'action': 'accept'})
        self.assertEqual(r.status_code, 200)
        self.ride.refresh_from_db()
        self.assertEqual(self.ride.driver_id, driver.id)
        self.assertEqual(self.ride.status, Ride.Status.ASSIGNED)
        self.assertEqual(self.ride.agreed_fare_kobo, 150000)
        self.assertEqual(self.ride.final_fare_kobo, 150000)  # cash/Paystack charge this
        self.assertEqual(self.ride.bidding_status, Ride.Bidding.CLOSED)
        # Second accept / late counter cannot steal the ride (race guard).
        driver2 = self.create_driver(2)
        self.client.force_login(driver2)
        self.assertEqual(self.post(f'/api/bidding/driver/rides/{self.ride.pk}/respond/',
                                   {'action': 'accept'}).status_code, 409)
        self.ride.refresh_from_db()
        self.assertEqual(self.ride.driver_id, driver.id)

    def test_counter_flow_passenger_chooses_stored_amount(self):
        d1, d2 = self.create_driver(1), self.create_driver(2, lat=9.078)
        self.open_bidding(150000)
        self.client.force_login(d1)
        r = self.post(f'/api/bidding/driver/rides/{self.ride.pk}/respond/',
                      {'action': 'counter', 'amount_kobo': 180000})
        self.assertEqual(r.status_code, 201)
        self.client.force_login(d2)
        self.post(f'/api/bidding/driver/rides/{self.ride.pk}/respond/',
                  {'action': 'counter', 'amount_kobo': 170000})
        # Counter below floor rejected.
        self.assertEqual(self.post(f'/api/bidding/driver/rides/{self.ride.pk}/respond/',
                                   {'action': 'counter', 'amount_kobo': 50000}).status_code, 422)
        self.client.force_login(self.p)
        state = self.client.get(f'/api/bidding/rides/{self.ride.pk}/').json()
        self.assertEqual([c['amount_kobo'] for c in state['counters']], [170000, 180000])
        self.assertIn('car', state['counters'][0])
        chosen = state['counters'][0]['bid_id']
        r = self.post(f'/api/bidding/rides/{self.ride.pk}/choose/', {'bid_id': chosen})
        self.assertEqual(r.status_code, 200)
        self.ride.refresh_from_db()
        self.assertEqual(self.ride.driver_id, d2.id)
        self.assertEqual(self.ride.agreed_fare_kobo, 170000)
        self.assertEqual(self.ride.final_fare_kobo, 170000)
        self.assertEqual(RideBid.objects.get(pk=chosen).status, RideBid.Status.ACCEPTED)
        self.assertEqual(RideBid.objects.filter(status=RideBid.Status.PENDING).count(), 0)
        # Choosing again fails.
        self.assertEqual(self.post(f'/api/bidding/rides/{self.ride.pk}/choose/',
                                   {'bid_id': chosen}).status_code, 409)

    def test_expiry_and_cancel(self):
        driver = self.create_driver(1)
        self.open_bidding()
        Ride.objects.filter(pk=self.ride.pk).update(
            bidding_expires_at=timezone.now() - timedelta(seconds=1))
        self.client.force_login(driver)
        self.assertEqual(self.post(f'/api/bidding/driver/rides/{self.ride.pk}/respond/',
                                   {'action': 'accept'}).status_code, 409)
        self.client.force_login(self.p)
        state = self.client.get(f'/api/bidding/rides/{self.ride.pk}/').json()
        self.assertEqual(state['bidding_status'], 'expired')
        # Reopen after expiry, then cancel bidding; ride survives for fixed dispatch.
        self.assertEqual(self.post(self.open_url, {'offer_kobo': 160000}).status_code, 201)
        r = self.post(f'/api/bidding/rides/{self.ride.pk}/cancel/', {})
        self.assertEqual(r.status_code, 200)
        self.ride.refresh_from_db()
        self.assertEqual(self.ride.bidding_status, Ride.Bidding.CANCELLED)
        self.assertEqual(self.ride.status, Ride.Status.REQUESTED)
        self.assertIsNone(self.ride.driver_id)

    def test_unauthorized_and_self_bid(self):
        self.open_bidding()
        # Passenger cannot use driver endpoints.
        self.assertEqual(self.client.get('/api/bidding/driver/open/').status_code, 403)
        self.assertEqual(self.post(f'/api/bidding/driver/rides/{self.ride.pk}/respond/',
                                   {'action': 'accept'}).status_code, 403)
        # Other passenger cannot see or choose on this ride.
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(f'/api/bidding/rides/{self.ride.pk}/').status_code, 404)
        self.assertEqual(self.post(f'/api/bidding/rides/{self.ride.pk}/cancel/', {}).status_code, 404)

    def test_decline_pass_hides_ride_and_withdraw(self):
        driver = self.create_driver(1)
        self.open_bidding()
        self.client.force_login(driver)
        self.post(f'/api/bidding/driver/rides/{self.ride.pk}/respond/',
                  {'action': 'counter', 'amount_kobo': 180000})
        bid = RideBid.objects.get()
        self.assertEqual(self.post(f'/api/bidding/driver/bids/{bid.pk}/withdraw/', {}).status_code, 200)
        self.assertEqual(RideBid.objects.get().status, RideBid.Status.WITHDRAWN)
        self.assertEqual(self.client.get('/api/bidding/driver/open/').json()['rides'], [])
