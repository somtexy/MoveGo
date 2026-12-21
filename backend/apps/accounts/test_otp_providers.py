"""Provider-agnostic OTP tests: Termii, bypass, email fallback, unconfigured.
No real SMS/email sent; providers mocked. Fictional numbers only."""
import json
import os
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from .models import PhoneOTP, RiderProfile

PHONE = "+2348030000000"
REQ = "/api/auth/phone/twilio/request/"
CHK = "/api/auth/phone/twilio/check/"


def clean_env(**extra):
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("TERMII", "TWILIO", "MOVEGO_OTP_BYPASS", "EMAIL_HOST"))}
    env.update(extra)
    return patch.dict(os.environ, env, clear=True)


class OtpProviderTests(TestCase):
    def post(self, path, data):
        return self.client.post(path, data=json.dumps(data), content_type="application/json")

    def test_unconfigured_clear_503(self):
        with clean_env():
            r = self.post(REQ, {"phone": PHONE})
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json().get("code"), "otp_provider_unconfigured")
        self.assertIn("TERMII_API_KEY", r.json()["error"])

    @patch("apps.accounts.otp_providers.termii_send")
    def test_termii_flow_hashed_and_one_time(self, send):
        with clean_env(TERMII_API_KEY="test-key"):
            self.assertEqual(self.post(REQ, {"phone": PHONE}).status_code, 200)
            phone, code = send.call_args.args
            self.assertEqual(phone, PHONE)
            self.assertEqual(len(code), 6)
            record = PhoneOTP.objects.get(phone=PHONE)
            self.assertNotEqual(record.code_digest, code)  # hashed at rest
            self.assertEqual(self.post(CHK, {"phone": PHONE, "code": "000000" if code != "000000" else "111111"}).status_code, 400)
            self.assertEqual(self.post(CHK, {"phone": PHONE, "code": code}).status_code, 200)
            self.assertEqual(self.client.get("/api/auth/me/").status_code, 200)
            # One-time: replay rejected.
            self.assertEqual(self.post(CHK, {"phone": PHONE, "code": code}).status_code, 400)

    def test_bypass_only_listed_number_and_env_code(self):
        env = dict(MOVEGO_OTP_BYPASS_NUMBERS=PHONE, MOVEGO_OTP_BYPASS_CODE="864209")
        with clean_env(**env):
            self.assertEqual(self.post(REQ, {"phone": PHONE}).status_code, 200)
            self.assertEqual(self.post(CHK, {"phone": PHONE, "code": "111111"}).status_code, 400)
            with self.assertLogs("movego.otp.audit", level="WARNING"):
                self.assertEqual(self.post(CHK, {"phone": PHONE, "code": "864209"}).status_code, 200)
            # Unlisted number cannot use the bypass code.
            other = "+2348050000000"
            self.post(REQ, {"phone": other})
            # No record/provider for unlisted number: rejected, never approved.
            self.assertIn(self.post(CHK, {"phone": other, "code": "864209"}).status_code, (400, 503))

    def test_bypass_disabled_by_default_and_weak_code_refused(self):
        with clean_env(MOVEGO_OTP_BYPASS_NUMBERS=PHONE, MOVEGO_OTP_BYPASS_CODE="123"):
            self.assertEqual(self.post(REQ, {"phone": PHONE}).status_code, 503)

    @patch("apps.accounts.otp_providers.email_send")
    @override_settings(EMAIL_HOST="smtp.example.com")
    def test_email_fallback_existing_account(self, send):
        user = get_user_model().objects.create_user(
            username="owner@example.com", email="owner@example.com")
        RiderProfile.objects.create(user=user, role="passenger", phone=PHONE, phone_verified=True)
        with clean_env(EMAIL_HOST="smtp.example.com"):
            r = self.post(REQ, {"phone": PHONE})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json()["channel"], "email")
            email, code = send.call_args.args
            self.assertEqual(email, "owner@example.com")
            self.assertEqual(self.post(CHK, {"phone": PHONE, "code": code}).status_code, 200)
