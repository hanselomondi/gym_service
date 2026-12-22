import pytest
from rest_framework.test import APIClient

from apps.tenancy.models import Role

from .factories import GymFactory, GymMembershipFactory


@pytest.fixture
def gym_a(db):
    return GymFactory(name="Ironworks", slug="ironworks")


@pytest.fixture
def gym_b(db):
    return GymFactory(name="Kilimani Fitness", slug="kilimani")


@pytest.fixture
def admin_a(gym_a):
    return GymMembershipFactory(gym=gym_a, role=Role.ADMIN).user


@pytest.fixture
def client_for():
    """API client signed in as `user`, acting on `gym` via the X-Gym header."""

    def make(user, gym=None):
        client = APIClient()
        client.force_authenticate(user)
        if gym is not None:
            client.credentials(HTTP_X_GYM=gym.slug)
        return client

    return make


@pytest.fixture(autouse=True)
def _offline_services(settings):
    """No test talks to Keycloak, Africa's Talking, M-Pesa or a mail server."""
    from django.core.cache import cache

    from apps.accounts.identity import FakeIdentityProvider

    settings.IDENTITY_PROVIDER = "apps.accounts.identity.FakeIdentityProvider"
    settings.SMS_BACKEND = "log"
    settings.MPESA_GATEWAY = "fake"
    settings.MPESA_CALLBACK_BASE_URL = "https://api.test"
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    settings.APP_BASE_URL = "http://app.test"
    settings.DELIVER_IN_BACKGROUND = False
    FakeIdentityProvider.reset()
    cache.clear()  # throttle counters
    yield
    FakeIdentityProvider.reset()
