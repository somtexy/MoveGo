"""Provider-agnostic OTP delivery for MoveGo.

Order: Termii (cheap, Nigeria-first) -> Twilio Verify (fallback) ->
email fallback (existing account email + SMTP configured) -> clear 503.

Owner bypass: MOVEGO_OTP_BYPASS_NUMBERS + MOVEGO_OTP_BYPASS_CODE env only,
disabled unless BOTH are set, never hardcoded. See README-OTP-FIX.md.
"""
import logging
import os

logger = logging.getLogger("movego.otp.audit")


def termii_configured():
    return bool(os.environ.get("TERMII_API_KEY", "").strip())


def twilio_configured():
    sid = os.environ.get("TWILIO_ACCOUNT_SID", "")
    token = os.environ.get("TWILIO_AUTH_TOKEN", "")
    service_sid = os.environ.get("TWILIO_VERIFY_SERVICE_SID", "")
    return sid.startswith("AC") and bool(token) and service_sid.startswith("VA")


def email_configured():
    from django.conf import settings
    return bool(getattr(settings, "EMAIL_HOST", "")) or bool(os.environ.get("EMAIL_HOST", "").strip())


def bypass_numbers():
    raw = os.environ.get("MOVEGO_OTP_BYPASS_NUMBERS", "")
    numbers = set()
    for part in raw.split(","):
        part = part.strip().replace(" ", "").replace("-", "")
        if part.startswith("0") and len(part) == 11:
            part = "+234" + part[1:]
        elif part.startswith("234") and len(part) == 13:
            part = "+" + part
        if part:
            numbers.add(part)
    return numbers


def bypass_code():
    code = os.environ.get("MOVEGO_OTP_BYPASS_CODE", "").strip()
    # Refuse weak/short bypass secrets; disabled unless a real secret is set.
    return code if len(code) >= 6 else ""


def bypass_enabled_for(phone):
    return bool(bypass_code()) and phone in bypass_numbers()


def termii_send(phone, code):
    """Send our own generated code via Termii SMS API. Raises on failure."""
    import requests
    api_key = os.environ["TERMII_API_KEY"].strip()
    sender = os.environ.get("TERMII_SENDER_ID", "MoveGo").strip() or "MoveGo"
    resp = requests.post(
        "https://api.ng.termii.com/api/sms/send",
        json={
            "api_key": api_key,
            "to": phone.lstrip("+"),
            "from": sender,
            "sms": f"Your MoveGo verification code is {code}. It expires in 10 minutes. Do not share it.",
            "type": "plain",
            "channel": os.environ.get("TERMII_CHANNEL", "generic").strip() or "generic",
        },
        timeout=15,
    )
    data = {}
    try:
        data = resp.json()
    except ValueError:
        pass
    if resp.status_code >= 400 or str(data.get("code", "")).lower() not in ("ok", "success", ""):
        # Never log the code or API key.
        logger.warning("Termii send failed status=%s provider_code=%s", resp.status_code, data.get("code"))
        raise RuntimeError("Termii SMS send failed")
    return data


def email_send(email, code):
    from django.conf import settings
    from django.core.mail import send_mail
    send_mail(
        "Your MoveGo verification code",
        f"Your MoveGo verification code is {code}. It expires in 10 minutes. Do not share it.",
        getattr(settings, "DEFAULT_FROM_EMAIL", None) or os.environ.get("EMAIL_FROM", "MoveGo <no-reply@movego.local>"),
        [email],
        fail_silently=False,
    )
