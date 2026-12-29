# MoveGo v3 — loading animations + complete payment flow (29 Dec)
Extract over repo root (frontend/ replaces frontend/), commit, push. Render redeploys; no migration.
## Loading (new: css/movego-loading.css + js/movego-loading.js, all 30 screens)
Splash (logo pulse + progress, auto-hide, never traps), top progress bar + page fade/slide transitions,
button spinners on primary/submit actions, skeleton shimmer for loading lists, map loading overlay
(pin bounce + shimmer until tiles paint), ride-search radar rings + bobbing car. Reduced-motion respected.
## Payment — complete down to payout
Cash: select → confirm ride → driver confirms cash received in-app (recorded, commission debt in driver wallet).
Paystack: now selectable (was disabled cash-only) → after trip, server initialize → Paystack checkout →
server verify/webhook before marked paid (redirect alone never proof). Fare breakdown on payment screen
(fare, ₦0 booking fee, driver receives after 15% commission, you-pay total; server locks final fare).
Receipt: trip-complete pulls real server receipt/payment status when available (preview labelled otherwise).
Wallet: driver wallet/earnings/payout request live (Driver → Earnings, ops-approved bank payout);
passenger wallet top-up honestly marked coming soon.
## Honest limit — live keys needed
Real Paystack money needs LIVE secret/public keys in Render env + webhook URL set in Paystack dashboard.
Until then Paystack is test mode. Never put secret key in frontend.
