# MoveGo OTP fix — Twilio free tier expired

## Log in TODAY (owner bypass, temporary)
1. Extract this zip over your MoveGo repo, commit, push. Render auto-deploys
   (no migration needed).
2. Render dashboard → MoveGo service → **Environment** → add:
   - `MOVEGO_OTP_BYPASS_NUMBERS` = your phone, e.g. `+2348012345678`
     (comma-separate if more than one; only listed numbers can bypass)
   - `MOVEGO_OTP_BYPASS_CODE` = a secret 6–8 digit code only you know.
     Invent it; never share it, never commit it to GitHub.
3. Save → Render redeploys. Open MoveGo, enter your number, tap
   "Send code" (no SMS will arrive — that is expected), then enter your
   bypass code. You are in.
4. **After recovery, delete both env vars** and redeploy. Every bypass
   login is audit-logged (`movego.otp.audit` warning in Render logs),
   rate-limited (5 attempts/hour window rules still apply), and disabled
   by default — it only exists while both env vars are set.

## Permanent fix: Termii (cheap Nigeria OTP)
1. Sign up at termii.com, verify your account/business, fund the wallet
   (small top-up; Nigerian OTP SMS is a few naira each).
2. Dashboard → API key: copy it. Register a Sender ID (e.g. `MoveGo`)
   and wait for approval; until approved, use Termii's default sender
   guidance in their dashboard.
3. Render → Environment → add:
   - `TERMII_API_KEY` = your Termii API key
   - `TERMII_SENDER_ID` = `MoveGo` (your approved sender ID)
   - optional `TERMII_CHANNEL` = `generic` (default)
4. Redeploy, delete the bypass env vars, test with a real number.

Provider order in code: **Termii → Twilio Verify → email fallback → clear
503 error** naming the missing config (no more silent failure).

## Twilio fallback (optional, if you ever re-fund it)
`TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_VERIFY_SERVICE_SID`.
Only used when `TERMII_API_KEY` is not set.

## Email fallback (optional)
If a verified account has an email and SMTP is configured, the code is
emailed when no SMS provider is set:
`EMAIL_HOST`, `EMAIL_PORT` (587), `EMAIL_HOST_USER`,
`EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS=true`,
`EMAIL_FROM=MoveGo <no-reply@yourdomain>`.

## Security kept
Codes are 6 digits, HMAC-hashed at rest, 10-minute expiry, 60-second
resend cooldown, max 5 sends/hour, max 5 check attempts, one-time use.
Bypass code lives only in Render env, never in code/GitHub, weak codes
under 6 characters are refused, and bypass use is audit-logged.
