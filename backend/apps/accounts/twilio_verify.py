"""MoveGo phone OTP endpoints: Termii primary, Twilio Verify fallback,
email fallback, env-only owner bypass. URLs kept for frontend compatibility."""
import hmac
import logging
import os
import re
import secrets
from datetime import timedelta

from django.contrib.auth import get_user_model, login
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_POST

from . import otp_providers
from .models import PhoneOTP, RiderProfile
from .otp import digest, normalize_phone, parse

audit = logging.getLogger("movego.otp.audit")

logger = logging.getLogger(__name__)
COOLDOWN = timedelta(seconds=60)
WINDOW = timedelta(hours=1)
MAX_SENDS = 5
MAX_CHECKS = 5


def fail(message, status=400):
    return JsonResponse({"error": message}, status=status)


def twilio_service():
    # Load secrets from environment, never browser code or public repositories.
    sid = os.environ.get("TWILIO_ACCOUNT_SID", "")
    token = os.environ.get("TWILIO_AUTH_TOKEN", "")
    service_sid = os.environ.get("TWILIO_VERIFY_SERVICE_SID", "")
    if not (sid.startswith("AC") and token and service_sid.startswith("VA")):
        raise RuntimeError("Twilio Verify is not configured")
    from twilio.rest import Client
    return Client(sid, token).verify.v2.services(service_sid)


@require_POST
@csrf_protect
def request_sms(request):
    data = parse(request)
    phone = normalize_phone(data.get("phone")) if data else None
    if not phone:
        return fail("Enter a valid Nigerian mobile number.")
    # Do not send OTP to a known conflicting number in a Google linking session.
    from .google_models import GoogleIdentity
    if request.user.is_authenticated and GoogleIdentity.objects.filter(user_id=request.user.pk).exists():
        owner = RiderProfile.objects.filter(phone=phone, phone_verified=True).exclude(user_id=request.user.pk).exists()
        if owner:
            return fail('This phone number already belongs to another MoveGo account.', 409)
    bypass = otp_providers.bypass_enabled_for(phone)
    use_termii = (not bypass) and otp_providers.termii_configured()
    service = None
    email_fallback = None
    if not bypass and not use_termii:
        try:
            service = twilio_service()
        except (RuntimeError, ImportError):
            service = None
        if service is None:
            # Email fallback: existing account with an email + SMTP configured.
            profile = RiderProfile.objects.select_related("user").filter(phone=phone, phone_verified=True).first()
            if profile and profile.user.email and otp_providers.email_configured():
                email_fallback = profile.user.email
            else:
                logger.error("OTP requested but no provider configured (set TERMII_API_KEY or Twilio env, or owner bypass)")
                return JsonResponse({
                    "error": "SMS verification is not configured on the server. "
                             "The owner must set TERMII_API_KEY (recommended) or Twilio credentials in Render environment variables.",
                    "code": "otp_provider_unconfigured",
                }, status=503)

    now = timezone.now()
    # Serializes per-phone requests under PostgreSQL. For high-volume production,
    # add IP/device rate limits and durable distributed throttling as well.
    with transaction.atomic():
        PhoneOTP.objects.get_or_create(phone=phone)
        record = PhoneOTP.objects.select_for_update().get(phone=phone)
        if record.last_sent_at and now - record.last_sent_at < COOLDOWN:
            return fail("Please wait before requesting another code.", 429)
        if not record.window_started_at or now - record.window_started_at >= WINDOW:
            record.window_started_at = now
            record.sends_in_window = 0
        if record.sends_in_window >= MAX_SENDS:
            return fail("Too many requests. Try again later.", 429)
        channel = "sms"
        code_digest = ""
        try:
            if bypass:
                # No SMS sent; owner enters the env bypass code. Audited.
                audit.warning("OTP bypass code requested for listed owner number (no SMS sent)")
                channel = "bypass"
            elif use_termii or email_fallback:
                code = f"{secrets.randbelow(1000000):06d}"
                if use_termii:
                    otp_providers.termii_send(phone, code)
                else:
                    otp_providers.email_send(email_fallback, code)
                    channel = "email"
                code_digest = digest(phone, code)
            else:
                response = service.verifications.create(to=phone, channel="sms")
                if response.status != "pending":
                    return fail("Unable to send verification code.", 503)
        except Exception:
            logger.exception("OTP send failed")
            return fail("Unable to send verification code. Check the SMS provider configuration/balance.", 503)
        record.window_started_at = record.window_started_at or now
        record.last_sent_at = now
        record.expires_at = now + timedelta(minutes=10)
        record.sends_in_window += 1
        record.attempts = 0
        record.verified_at = None
        record.code_digest = code_digest  # Empty digest = Twilio Verify mode.
        record.save()
    message = ("Verification code sent to your email." if channel == "email"
               else "If eligible, a verification SMS has been requested.")
    return JsonResponse({"message": message, "channel": channel, "resend_after_seconds": 60})


@require_POST
@csrf_protect
def check_sms(request):
    data = parse(request)
    phone = normalize_phone(data.get("phone")) if data else None
    code = data.get("code") if data else None
    if not phone or not isinstance(code, str) or not re.fullmatch(r"\d{6,8}", code):
        return fail("Enter a valid phone number and verification code.")
    service = None  # Resolved lazily; own-code/bypass modes need no provider.

    now = timezone.now()
    # Record a check before calling the remote service, including failed checks.
    with transaction.atomic():
        record = PhoneOTP.objects.select_for_update().filter(phone=phone).first()
        if not record or not record.last_sent_at or record.verified_at:
            return fail("Request a new verification code.")
        if record.attempts >= MAX_CHECKS:
            return fail("Too many attempts. Request another code.", 429)
        record.attempts += 1
        record.save(update_fields=["attempts"])
    record_snapshot = PhoneOTP.objects.filter(phone=phone).first()
    approved = False
    if otp_providers.bypass_enabled_for(phone):
        if hmac.compare_digest(code, otp_providers.bypass_code()):
            approved = True
            audit.warning("OTP BYPASS LOGIN used for listed owner number; remove MOVEGO_OTP_BYPASS_* env vars after recovery")
        # Wrong code for a bypass-listed number: incorrect, never fall through
        # to another provider (attempt already counted/rate-limited above).
    elif record_snapshot and record_snapshot.code_digest:
        # Own-code mode (Termii/email): hashed, expiring, attempt-limited above.
        if (record_snapshot.expires_at and timezone.now() < record_snapshot.expires_at
                and hmac.compare_digest(record_snapshot.code_digest, digest(phone, code))):
            approved = True
    else:
        try:
            service = twilio_service()
        except (RuntimeError, ImportError):
            return JsonResponse({
                "error": "SMS verification is not configured on the server. "
                         "The owner must set TERMII_API_KEY (recommended) or Twilio credentials in Render environment variables.",
                "code": "otp_provider_unconfigured",
            }, status=503)
        try:
            result = service.verification_checks.create(to=phone, code=code)
        except Exception:
            logger.exception("Twilio SMS check failed")
            return fail("Could not verify the code. Try again.", 503)
        approved = result.status == "approved"
    if not approved:
        return fail("Incorrect or expired verification code.")

    with transaction.atomic():
        record = PhoneOTP.objects.select_for_update().get(phone=phone)
        if record.verified_at:
            return fail("Code already used. Request another.")
        # A Google session can link a newly verified phone, never switch accounts.
        from .google_models import GoogleIdentity
        is_google_session = (request.user.is_authenticated and
                             GoogleIdentity.objects.filter(user_id=request.user.pk).exists())
        if is_google_session:
            existing = RiderProfile.objects.select_for_update().filter(phone=phone, phone_verified=True).exclude(user_id=request.user.pk).first()
            if existing:
                return fail('This phone number is already linked to another MoveGo account. Sign in to that account or contact support.', 409)
            user = get_user_model().objects.select_for_update().get(pk=request.user.pk)
            profile = RiderProfile.objects.select_for_update().filter(user=user).first()
            if not profile:
                return fail('Your account profile is missing. Contact support.', 409)
            if profile.phone_verified and profile.phone != phone:
                return fail('Your account already has a verified phone number. Contact support to change it.', 409)
            profile.phone = phone
            profile.phone_verified = True
            profile.save(update_fields=['phone', 'phone_verified'])
        else:
            profile = RiderProfile.objects.select_related("user").filter(phone=phone, phone_verified=True).first()
            if profile:
                user = profile.user
            else:
                User = get_user_model()
                username = "phone_" + phone[1:]
                user = User.objects.filter(username=username).first()
                if user:
                    profile = RiderProfile.objects.filter(user=user).first()
                    if not profile or profile.phone not in ("", phone):
                        return fail("Account conflict. Contact support.", 409)
                    profile.phone = phone
                    profile.phone_verified = True
                    profile.save(update_fields=["phone", "phone_verified"])
                else:
                    user = User(username=username)
                    user.set_unusable_password()
                    try:
                        user.save()
                        RiderProfile.objects.create(user=user, role="passenger", phone=phone, phone_verified=True)
                    except IntegrityError:
                        return fail("Account conflict. Try again.", 409)
        record.verified_at = timezone.now()
        record.code_digest = ""
        record.save(update_fields=["verified_at", "code_digest"])
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    return JsonResponse({"message": "Phone verified.", "phone_verified": True, "user_id": user.pk, "next_url": "/app/passenger/role.html"})
