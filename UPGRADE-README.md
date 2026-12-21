# MoveGo Complete Upgrade (20 Dec 2026)

One extract over the MoveGo repo. Includes inDrive-style bidding + all audit
must-haves + scheduled rides. Then:

```
cd backend
python manage.py migrate
python manage.py runserver
```

Scheduled-ride reminders/activation run from cron (every minute):

```
python manage.py activate_scheduled_rides
```

## What's inside
- **Bidding**: passenger offers price, drivers counter, agreed fare locks.
- **Scheduled rides**: book ahead (e.g. tomorrow 04:00 Africa/Lagos) from
  passenger menu "Schedule a ride"; fixed fare or offer-your-price; drivers
  claim ahead from driver/scheduled.html; reminders 60/15 min; activation
  creates the real ride (claimed driver assigned, or bidding/search opens).
  Cancel free >2h before, fee recorded inside 2h; reschedule supported.
- **Driver money**: 15% commission (configurable), wallet/ledger, cash-trip
  commission debt, bank details, payout requests, admin approve/reject.
  Settle a completed ride: POST /api/ops/rides/<id>/settle/
- **Ratings** two-way, **in-trip chat**, **pickup PIN**, **SOS** (alerts staff
  in-app), **trip-share link** (public, no passenger phone), **cancellation**
  both sides with fee/no-show rules (fees recorded pending collection — no
  passenger wallet yet, stated in API responses).
- **Notifications**: real in-app records. Push is FCM-ready: set
  FCM_SERVER_KEY env + register device tokens; without the key push reports
  honestly as not configured.
- **Support**: trip-linked tickets to admin inbox with replies.
- **Tariffs**: DB-configurable incl. Keke; receipt endpoint with breakdown.
- **Admin console**: frontend/admin.html (staff only) — overview, rides,
  driver KYC approve/reject, payouts, support, tariffs, commission/fees,
  SOS, suspend user, scheduled rides.
- **Demo split closed**: history/notifications/help/safety/driver-assigned/
  trip-complete wired to real APIs; demo cars removed from home map.
- **Privacy/terms** pages with NDPR basics (review with a lawyer before launch).

## Honest limits
- Masked voice call needs a telephony provider (Twilio etc.) — chat is real,
  call masking is not faked.
- Cancellation/no-show fees are recorded, not auto-charged.
- Payout approval records the debit; actual bank transfer is manual.
- Tariff seed values are the previous starter rates — approve real tariffs in
  the admin console before charging.
- Android app (Capacitor, separate build) wraps this same frontend; re-sync
  it after extracting this upgrade so new pages ship in the app.
