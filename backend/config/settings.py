"""Django settings for the gym platform API.

One settings module for every environment. Anything that differs between
local, dev and prod comes from environment variables (12-factor), so the same
Docker image runs everywhere. See `.env.example` for the full list.
"""

import base64
import hashlib
from pathlib import Path

import environ
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env()
# parse_comments: allow "KEY=value  # note" lines, as in .env.example.
environ.Env.read_env(BASE_DIR / ".env", overwrite=False, parse_comments=True)

APP_ENV = env.str("APP_ENV", default="local").strip()  # local | test | dev | prod
DEBUG = env.bool("DJANGO_DEBUG", default=APP_ENV == "local")
# Local and test runs get a throwaway key; dev and prod must set one.
# An empty value counts as unset (e.g. "DJANGO_SECRET_KEY=   # set in dev/prod").
SECRET_KEY = env.str("DJANGO_SECRET_KEY", default="").strip()
if not SECRET_KEY:
    if APP_ENV not in {"local", "test"}:
        raise ImproperlyConfigured("Set the DJANGO_SECRET_KEY environment variable")
    SECRET_KEY = "insecure-local-only-key"

ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1", ".localhost"])
CSRF_TRUSTED_ORIGINS = env.list("DJANGO_CSRF_TRUSTED_ORIGINS", default=[])
CORS_ALLOWED_ORIGINS = env.list("CORS_ALLOWED_ORIGINS", default=["http://localhost:3000"])
CORS_ALLOW_HEADERS = (
    "accept",
    "authorization",
    "content-type",
    "idempotency-key",
    "x-gym",
)

# Root domain that gym subdomains hang off, e.g. "gymplatform.co.ke" makes
# "ironworks.gymplatform.co.ke" resolve to the gym with slug "ironworks".
PLATFORM_BASE_DOMAIN = env.str("PLATFORM_BASE_DOMAIN", default="localhost")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.postgres",
    # third party
    "corsheaders",
    "rest_framework",
    "django_filters",
    "drf_spectacular",
    "simple_history",
    # local
    "apps.core",
    "apps.accounts",
    "apps.tenancy",
    "apps.messaging",
    "apps.subscriptions",
    "apps.payments",
    "apps.visits",
    "apps.reports",
    "apps.scheduling",
    "apps.events",
    "apps.notifications",
    "apps.expenses",
    "apps.inventory",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.tenancy.middleware.TenantMiddleware",
    "simple_history.middleware.HistoryRequestMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

DATABASES = {
    "default": env.db("DATABASE_URL", default="postgres://gym:gym@localhost:5432/gym"),
}
DATABASES["default"]["CONN_MAX_AGE"] = env.int("DB_CONN_MAX_AGE", default=60)
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "accounts.User"

LANGUAGE_CODE = "en-gb"
TIME_ZONE = "Africa/Nairobi"  # display default; each gym can override
USE_I18N = True
USE_TZ = True  # store UTC

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

# --- Identity (Keycloak / any OIDC provider) --------------------------------
OIDC_ISSUER = env.str("OIDC_ISSUER", default="http://localhost:8080/realms/gym-dev")
OIDC_AUDIENCE = env.str("OIDC_AUDIENCE", default="gym-api")
OIDC_JWKS_URL = env.str("OIDC_JWKS_URL", default=f"{OIDC_ISSUER}/protocol/openid-connect/certs")
OIDC_PLATFORM_ADMIN_ROLE = env.str("OIDC_PLATFORM_ADMIN_ROLE", default="platform_admin")

# The API's own Keycloak account, for creating logins and setting passwords
# (apps.accounts.identity). KEYCLOAK_URL is the server as the API reaches it, which
# inside Docker can differ from the issuer the browser sees.
_issuer_base, _, _issuer_realm = OIDC_ISSUER.rstrip("/").rpartition("/realms/")
KEYCLOAK_URL = env.str("KEYCLOAK_URL", default=_issuer_base)
KEYCLOAK_REALM = env.str("KEYCLOAK_REALM", default=_issuer_realm)
KEYCLOAK_ADMIN_CLIENT_ID = env.str("KEYCLOAK_ADMIN_CLIENT_ID", default="gym-backend")
# Empty counts as unset, so a blank line in .env still gets the local dev secret.
KEYCLOAK_ADMIN_CLIENT_SECRET = env.str("KEYCLOAK_ADMIN_CLIENT_SECRET", default="") or (
    "gym-backend-dev-secret" if APP_ENV in {"local", "test"} else ""
)
IDENTITY_PROVIDER = env.str("IDENTITY_PROVIDER", default="apps.accounts.identity.KeycloakAdminClient")

# --- Onboarding and messages -----------------------------------------------
# Where people open the web app; activation links point here.
APP_BASE_URL = env.str("APP_BASE_URL", default="http://app.localhost:3000").rstrip("/")
INVITATION_TTL_HOURS = env.int("INVITATION_TTL_HOURS", default=48)

# SMS: "log" writes messages to the log only (local); "africastalking" sends them
# (username "sandbox" on dev, which shows them in Africa's Talking's simulator).
SMS_BACKEND = env.str("SMS_BACKEND", default="log")
AFRICASTALKING_USERNAME = env.str("AFRICASTALKING_USERNAME", default="sandbox")
AFRICASTALKING_API_KEY = env.str("AFRICASTALKING_API_KEY", default="")
AFRICASTALKING_SENDER_ID = env.str("AFRICASTALKING_SENDER_ID", default="")

# Web Push. Generate a key pair once per environment (see CONTRIBUTING.md); without one,
# push is off and the app doesn't offer it.
VAPID_PUBLIC_KEY = env.str("VAPID_PUBLIC_KEY", default="")
VAPID_PRIVATE_KEY = env.str("VAPID_PRIVATE_KEY", default="")
VAPID_SUBJECT = env.str("VAPID_SUBJECT", default="mailto:support@gymplatform.co.ke")
# Campaign SMS parts included each month per gym; service SMS never counts.
CAMPAIGN_SMS_PER_MONTH = env.int("CAMPAIGN_SMS_PER_MONTH", default=400)
# Deliver a campaign's messages on a background thread after the request (tests: inline).
DELIVER_IN_BACKGROUND = env.bool("DELIVER_IN_BACKGROUND", default=True)

# --- Secrets stored in the database ------------------------------------------
# Fernet keys for encrypted fields (apps.core.encryption); the first one encrypts.
# Make one with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
# Local, test and image-build runs derive a throwaway key from SECRET_KEY; dev and prod must
# set them (losing them makes the stored secrets unreadable).
FIELD_ENCRYPTION_KEYS = env.list(
    "FIELD_ENCRYPTION_KEYS",
    default=(
        [base64.urlsafe_b64encode(hashlib.sha256(SECRET_KEY.encode()).digest()).decode()]
        if APP_ENV in {"local", "test", "build"}
        else environ.Env.NOTSET
    ),
)

# --- Visit requests --------------------------------------------------------------
# Most new requests one gym takes from its public site in a day (gym time). Requests cost
# nothing until an admin answers, but this caps the pile a script could leave.
VISIT_REQUESTS_PER_GYM_PER_DAY = env.int("VISIT_REQUESTS_PER_GYM_PER_DAY", default=100)

# --- Payments ------------------------------------------------------------------
# "fake" pretends to be M-Pesa (local and e2e: prompts succeed after a few seconds; numbers
# ending in 000 decline). "daraja" calls Safaricom, sandbox or production per gym.
MPESA_GATEWAY = env.str("MPESA_GATEWAY", default="fake")
# Public HTTPS address of this API, for Safaricom's payment callbacks. Without one (as on a
# laptop) payments are still confirmed, by asking Daraja for their status.
MPESA_CALLBACK_BASE_URL = env.str("MPESA_CALLBACK_BASE_URL", default="").rstrip("/")
# Sandbox app keys, used by seed_dev to give the demo gym an M-Pesa account.
DARAJA_SANDBOX_CONSUMER_KEY = env.str("DARAJA_SANDBOX_CONSUMER_KEY", default="")
DARAJA_SANDBOX_CONSUMER_SECRET = env.str("DARAJA_SANDBOX_CONSUMER_SECRET", default="")

EMAIL_BACKEND = env.str("EMAIL_BACKEND", default="django.core.mail.backends.console.EmailBackend")
EMAIL_HOST = env.str("EMAIL_HOST", default="localhost")
EMAIL_PORT = env.int("EMAIL_PORT", default=587)
EMAIL_HOST_USER = env.str("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env.str("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=True)
DEFAULT_FROM_EMAIL = env.str("DEFAULT_FROM_EMAIL", default="Gym Platform <no-reply@localhost>")

# --- API --------------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["apps.accounts.authentication.OIDCAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_PAGINATION_CLASS": "apps.core.api.pagination.CreatedCursorPagination",
    "PAGE_SIZE": 50,
    "DEFAULT_SCHEMA_CLASS": "apps.core.api.schema.PlatformAutoSchema",
    "EXCEPTION_HANDLER": "apps.core.api.errors.problem_details_handler",
    "UNAUTHENTICATED_USER": "django.contrib.auth.models.AnonymousUser",
    "TEST_REQUEST_DEFAULT_FORMAT": "json",
    # Only the public endpoints are throttled, per visitor IP (apps/core/api/throttling.py).
    "DEFAULT_THROTTLE_RATES": {
        "invitations": env.str("INVITATION_THROTTLE_RATE", default="30/hour"),
        "visit-requests": env.str("VISIT_REQUEST_THROTTLE_RATE", default="10/hour"),
    },
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Gym Platform API",
    "DESCRIPTION": (
        "Multi-tenant API for gyms: memberships, payments, door access, schedules and "
        "notifications.\n\n"
        "**Authentication**: OIDC bearer tokens (`Authorization: Bearer <access token>`).\n\n"
        "**Tenancy**: most endpoints act on one gym. Send the gym's slug in the `X-Gym` header, "
        "or call the API through the gym's own host name.\n\n"
        "**Errors**: every error is an RFC 9457 problem-details document "
        "(`application/problem+json`).\n\n"
        "**State changes**: stateful resources list `available_transitions` and change state "
        "only through `POST …/{id}/transitions/{name}/`."
    ),
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "SERVE_PERMISSIONS": ["rest_framework.permissions.AllowAny"],  # docs are public
    "SCHEMA_PATH_PREFIX": r"/api/v1",
    "COMPONENT_SPLIT_REQUEST": True,
    # Schema generation runs outside any request, so it must use the unscoped manager.
    "DEFAULT_QUERY_MANAGER": "_default_manager",
    "ENUM_NAME_OVERRIDES": {
        "RoleEnum": "apps.tenancy.models.Role",
        "MembershipStateEnum": "apps.tenancy.models.GymMembership.State",
        "InvitationStateEnum": "apps.tenancy.models.Invitation.State",
        "ChannelEnum": "apps.messaging.models.Channel",
        "PlanCategoryEnum": "apps.subscriptions.models.PlanCategory",
        "DurationUnitEnum": "apps.subscriptions.models.DurationUnit",
        "PlanEligibilityEnum": "apps.subscriptions.models.PlanEligibility",
        # Plans and class types share this set: active or retired.
        "ActiveRetiredEnum": "apps.subscriptions.models.PlanState",
        "EligibilityRuleEnum": "apps.subscriptions.models.EligibilityRule",
        "EligibilityStateEnum": "apps.subscriptions.models.EligibilityState",
        "SubscriptionStateEnum": "apps.subscriptions.models.SubscriptionState",
        "DependantStateEnum": "apps.subscriptions.models.DependantState",
        "PaymentMethodEnum": "apps.payments.models.PaymentMethod",
        "PaymentStateEnum": "apps.payments.models.PaymentState",
        "VisitStateEnum": "apps.visits.models.VisitState",
        "PartOfDayEnum": "apps.visits.models.PartOfDay",
        "ScheduleItemKindEnum": "apps.scheduling.models.ItemKind",
        "ScheduleItemStateEnum": "apps.scheduling.models.ItemState",
        "EventStateEnum": "apps.events.models.EventState",
        "RegistrationStateEnum": "apps.events.models.RegistrationState",
        "EquipmentStateEnum": "apps.inventory.models.EquipmentState",
        "EquipmentAreaEnum": "apps.inventory.models.EquipmentArea",
        "MovementKindEnum": "apps.inventory.models.MovementKind",
        "ExpenseMethodEnum": "apps.expenses.models.ExpenseMethod",
        # What the front desk can record by hand, for memberships and event spots alike.
        "RecordPaymentMethodEnum": ["cash", "mpesa_code"],
    },
}

ERROR_DOCS_BASE_URL = env.str("ERROR_DOCS_BASE_URL", default="https://docs.gymplatform.dev/errors/")

# --- Security ---------------------------------------------------------------
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")  # Render terminates TLS
# DJANGO_HTTPS=false runs dev/prod settings over plain HTTP, for the local
# production-like stack (compose.deployed.yml). Never set it on Render.
if APP_ENV in {"dev", "prod"} and env.bool("DJANGO_HTTPS", default=True):
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=3600)
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_REDIRECT_EXEMPT = [r"^healthz$"]

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": env.str("LOG_LEVEL", default="INFO")},
}

# --- Sentry -----------------------------------------------------------------
SENTRY_DSN = env.str("SENTRY_DSN", default="")
if SENTRY_DSN:
    import sentry_sdk

    from apps.core.observability import scrub_event

    sentry_sdk.init(
        dsn=SENTRY_DSN,
        environment=APP_ENV,
        release=env.str("RENDER_GIT_COMMIT", default="local"),
        traces_sample_rate=env.float("SENTRY_TRACES_SAMPLE_RATE", default=0.2),
        # Sentry SDK 3: no user identity, request bodies or SQL parameters leave the API.
        data_collection={"user_info": False, "http_bodies": [], "database_query_data": False},
        before_send=scrub_event,
    )
