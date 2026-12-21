# MoveGo inDrive-style bidding

Passenger names a price; nearby approved drivers accept, pass, or counter;
passenger picks a counter. Agreed price locks server-side into
`agreed_fare_kobo` + `final_fare_kobo`, so cash/Paystack charge the agreed amount.

## Flow / API (`/api/bidding/`)
- Passenger `POST rides/<id>/open/ {offer_kobo}` — floor max(₦500, 60% suggested),
  cap 200% suggested; window 180s. Settings: `MOVEGO_BID_FLOOR_KOBO`,
  `MOVEGO_BID_FLOOR_RATIO`, `MOVEGO_BID_CAP_RATIO`, `MOVEGO_BIDDING_SECONDS`,
  `MOVEGO_COUNTER_CAP_RATIO` (default 3.0).
- Passenger `GET rides/<id>/` — state + counters (price, driver, car, plate, ETA;
  rating null until ratings backend exists).
- Passenger `POST rides/<id>/choose/ {bid_id}` / `POST rides/<id>/cancel/ {}`
- Driver `GET driver/open/` — open offers within radius (approved, online, fresh GPS).
- Driver `POST driver/rides/<id>/respond/ {action: accept|counter|decline, amount_kobo?}`
- Driver `POST driver/bids/<id>/withdraw/ {}`

Race safety: conditional update on the ride row — exactly one accept/pick wins.
Expiry/cancel close all pending counters. Cancelling the ride also closes bidding.

## Integrate
1. Extract zip over the MoveGo repo (same paths).
2. `python manage.py migrate` (rides 0004_bidding).
3. Android/Capacitor build: include updated `frontend/` — bidding panels are on
   passenger `confirm-ride.html` and driver `home.html`, polling every 4s.
   API base must point at the deployed Django backend (same-origin assumption
   in bidding.js fetch paths, like ride-offers.js).

## Honest limits
- Polling, not push: FCM push still needed for instant driver pings.
- No ratings backend yet (UI shows "New driver").
- Tariffs still starter/illustrative; floor derives from suggested fare.
- Driver commission/wallet/payouts still not built (separate gap).
