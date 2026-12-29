# MoveGo v4 — glitch sweep (29 Dec)
Extract over repo root (frontend/ replaces frontend/ in C:\movego), commit, push.
If push is rejected: git pull origin main --rebase, resolve any conflicts, then git push origin main.
Render redeploys; no migration. Hard-refresh / clear site data once on phone (cache-bust v4 included).

## Fixed from phone screenshots + all-30-screen render sweep (390x844)
- Green map background REMOVED everywhere (welcome, onboarding, phone join, OTP verify):
  dark #111 background with subtle dark street pattern, matching the rest of the app.
- Phone join: empty black top slab gone, dark back tile with white arrow, white heading,
  readable subtitle, flag + +234 + "Phone number" field (placeholder no longer cut),
  lime Next button full width.
- OTP verify: "Enter the code" white on dark, readable subtext, 6 dark digit boxes,
  disabled Verify state readable, Resend readable, chat icon dark tile with lime icon.
- Home: verified-drivers banner fully above the sheet (no longer cut off), ALL category
  icons visible (Ride/Keke/Comfort/inHurry/Couriers — original icon files unchanged,
  shown on white chips so dark vehicles read on dark), "Your price ₦ 2,500" no overlap.
- All pages: back buttons dark/visible, white blank tiles fixed (payment methods, passkey,
  driver tracking, receipt, vehicle row), low-contrast text fixed, notifications filters
  no longer cut off, destination swap button clear of fields, auth gate dark, logo readable
  on dark (white chip, original logo unchanged), theme-color dark, splash only on entry
  screens once per session (max 900ms, never traps), loading animations kept.
- No fake features added. Map remains free OpenStreetMap (dark-filtered, needs internet
  for tiles). Paystack live keys/webhook still needed for real money (test mode until then).
