"""Settings for each environment: secret key rules, HTTPS hardening, Sentry with scrubbing."""

from __future__ import annotations

import runpy

import pytest
import sentry_sdk
from django.conf import settings as django_settings
from django.core.exceptions import ImproperlyConfigured

SETTINGS_FILE = str(django_settings.BASE_DIR / "config" / "settings.py")


def load(monkeypatch, **env):
    """Evaluate config/settings.py afresh with `env` set, as a deploy would start it."""
    for name in ("DJANGO_SECRET_KEY", "DJANGO_HTTPS", "SENTRY_DSN", "FIELD_ENCRYPTION_KEYS"):
        monkeypatch.delenv(name, raising=False)
    if env.get("APP_ENV") in {"dev", "prod"}:
        env.setdefault("FIELD_ENCRYPTION_KEYS", "Y2ktb25seS1ub3Qtc2VjcmV0LWNpLW9ubHktbm90LXM=")
    for name, value in env.items():
        if value is not None:  # None: leave it unset
            monkeypatch.setenv(name, value)
    return runpy.run_path(SETTINGS_FILE)


def test_local_runs_get_a_throwaway_secret_key(monkeypatch):
    assert load(monkeypatch, APP_ENV="local")["SECRET_KEY"] == "insecure-local-only-key"


def test_deployed_environments_need_a_secret_key(monkeypatch):
    with pytest.raises(ImproperlyConfigured, match="DJANGO_SECRET_KEY"):
        load(monkeypatch, APP_ENV="prod", DJANGO_SECRET_KEY="   ")


def test_deployed_environments_force_https(monkeypatch):
    config = load(monkeypatch, APP_ENV="prod", DJANGO_SECRET_KEY="k" * 50, SECURE_HSTS_SECONDS="60")

    assert config["SECRET_KEY"] == "k" * 50
    assert config["SECURE_SSL_REDIRECT"] is True
    assert config["SESSION_COOKIE_SECURE"] and config["CSRF_COOKIE_SECURE"]
    assert config["SECURE_HSTS_SECONDS"] == 60
    assert config["SECURE_REDIRECT_EXEMPT"] == [r"^healthz$"]


def test_the_local_deployed_stack_can_run_over_http(monkeypatch):
    config = load(monkeypatch, APP_ENV="dev", DJANGO_SECRET_KEY="k" * 50, DJANGO_HTTPS="false")

    assert "SECURE_SSL_REDIRECT" not in config


def test_sentry_starts_with_the_scrubber_and_no_personal_data(monkeypatch):
    from apps.core.observability import scrub_event

    seen = {}
    monkeypatch.setattr(sentry_sdk, "init", lambda **options: seen.update(options))

    load(monkeypatch, APP_ENV="dev", DJANGO_SECRET_KEY="k" * 50, SENTRY_DSN="https://key@sentry.test/1")

    assert seen["dsn"] == "https://key@sentry.test/1"
    assert seen["environment"] == "dev"
    assert seen["before_send"] is scrub_event
    assert seen["data_collection"]["user_info"] is False


def test_deployed_environments_need_encryption_keys(monkeypatch):
    with pytest.raises(ImproperlyConfigured, match="FIELD_ENCRYPTION_KEYS"):
        load(monkeypatch, APP_ENV="prod", DJANGO_SECRET_KEY="k" * 50, FIELD_ENCRYPTION_KEYS=None)
