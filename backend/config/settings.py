"""MoveGo backend foundation — no simulated auth, bookings or payments."""
import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent


load_dotenv(BASE_DIR / ".env")
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "insecure-development-only-change-before-deploying")
DEBUG = os.environ.get("DJANGO_DEBUG", "true").lower() == "true"
if not DEBUG and SECRET_KEY.startswith("insecure-development"):
    raise RuntimeError("Set a secure DJANGO_SECRET_KEY before deploying")
ALLOWED_HOSTS = [
    h.strip()
    for h in os.environ.get(
         "DJANGO_ALLOWED_HOSTS",
        "127.0.0.1,localhost,movego-7n7u.onrender.com"
    ).split(",")
    if h.strip()
]
INSTALLED_APPS = [
    "corsheaders",
    "django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes",
    "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles",
    "rest_framework", "apps.accounts", "apps.rides", "apps.drivers", "apps.ops",
]
MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware", "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware", "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware", "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "config.urls"
TEMPLATES = [{"BACKEND":"django.template.backends.django.DjangoTemplates","DIRS":[],"APP_DIRS":True,"OPTIONS":{"context_processors":[
    "django.template.context_processors.debug", "django.template.context_processors.request",
    "django.contrib.auth.context_processors.auth", "django.contrib.messages.context_processors.messages",
]}}]
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"
if os.environ.get("POSTGRES_DB"):
    DATABASES = {"default": {
        "ENGINE":"django.db.backends.postgresql", "NAME":os.environ["POSTGRES_DB"],
        "USER":os.environ.get("POSTGRES_USER", "postgres"),
        "PASSWORD":os.environ.get("POSTGRES_PASSWORD", ""),
        "HOST":os.environ.get("POSTGRES_HOST", "127.0.0.1"),
        "PORT":os.environ.get("POSTGRES_PORT", "5432"),
        "CONN_MAX_AGE":60,
    }}
else:
    # Local bootstrapping only; production uses PostgreSQL.
    DATABASES = {"default":{"ENGINE":"django.db.backends.sqlite3", "NAME":BASE_DIR / "db.sqlite3"}}
AUTH_PASSWORD_VALIDATORS = [
    {"NAME":"django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME":"django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME":"django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME":"django.contrib.auth.password_validation.NumericPasswordValidator"},
]
LANGUAGE_CODE = "en-us"
TIME_ZONE = "Africa/Lagos"
USE_I18N = True
USE_TZ = True
STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
REST_FRAMEWORK = {
    "DEFAULT_PERMISSION_CLASSES":["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_AUTHENTICATION_CLASSES":["rest_framework.authentication.SessionAuthentication"],
}
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

# Never enable the development OTP transport in production.
MOVEGO_OTP_DEV_CONSOLE = DEBUG and os.environ.get("MOVEGO_OTP_DEV_CONSOLE", "false").lower() == "true"

SESSION_EXPIRE_AT_BROWSER_CLOSE = False

SESSION_COOKIE_AGE = 2592000

SESSION_SAVE_EVERY_REQUEST = True

# Push notifications (FCM). Set FCM_SERVER_KEY in the environment to enable;
# without it, in-app notifications still work and push is honestly reported off.
FCM_SERVER_KEY = os.environ.get("FCM_SERVER_KEY", "")

# --- Android app (Capacitor) cross-origin access ---
CORS_ALLOWED_ORIGINS = ["https://localhost", "capacitor://localhost"]
CORS_ALLOW_CREDENTIALS = True
CSRF_TRUSTED_ORIGINS = ["https://localhost", "capacitor://localhost",
                        "https://movego-7n7u.onrender.com"]
SESSION_COOKIE_SAMESITE = "None"
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SAMESITE = "None"
CSRF_COOKIE_SECURE = True

# --- OTP providers (Termii primary, Twilio fallback, email fallback) ---
# Secrets live only in environment variables; see README-OTP-FIX.md.
EMAIL_HOST = os.environ.get("EMAIL_HOST", "")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.environ.get("EMAIL_USE_TLS", "true").lower() == "true"
DEFAULT_FROM_EMAIL = os.environ.get("EMAIL_FROM", "MoveGo <no-reply@movego.local>")
