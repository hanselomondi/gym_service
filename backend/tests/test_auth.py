"""OIDC bearer-token authentication against a locally generated key."""

import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from apps.accounts import authentication
from apps.accounts.models import User

from .factories import GymMembershipFactory

ISSUER = "http://localhost:8080/realms/gym-dev"


@pytest.fixture
def signing_key(db, monkeypatch, settings):
    settings.OIDC_ISSUER = ISSUER
    settings.OIDC_AUDIENCE = "gym-api"
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    class Resolver:
        def key_for(self, token):
            return key.public_key()

    monkeypatch.setattr(authentication, "get_key_resolver", lambda: Resolver())
    return key


def make_token(key, **overrides):
    now = int(time.time())
    claims = {
        "iss": ISSUER,
        "aud": "gym-api",
        "sub": "kc-123",
        "iat": now,
        "exp": now + 300,
        "preferred_username": "wanjiku",
        "email": "wanjiku@example.com",
        "given_name": "Wanjiku",
        "family_name": "Kamau",
        "realm_access": {"roles": []},
    }
    claims.update(overrides)
    return jwt.encode(claims, key, algorithm="RS256")


def get_me(client, token):
    return client.get("/api/v1/me/", HTTP_AUTHORIZATION=f"Bearer {token}")


def test_valid_token_creates_user_and_lists_gyms(client, signing_key, gym_a):
    res = get_me(client, make_token(signing_key))
    assert res.status_code == 200
    user = User.objects.get(idp_subject="kc-123")
    assert (user.first_name, user.email) == ("Wanjiku", "wanjiku@example.com")
    assert res.json()["gyms"] == []

    GymMembershipFactory(gym=gym_a, user=user)
    assert get_me(client, make_token(signing_key)).json()["gyms"][0]["gym_slug"] == "ironworks"


def test_platform_admin_role_from_realm_roles(client, signing_key):
    token = make_token(signing_key, realm_access={"roles": ["platform_admin"]})
    assert get_me(client, token).json()["is_platform_admin"] is True


@pytest.mark.parametrize(
    "overrides",
    [{"aud": "someone-else"}, {"iss": "https://evil.example"}, {"exp": int(time.time()) - 120}],
    ids=["wrong-audience", "wrong-issuer", "expired"],
)
def test_bad_tokens_are_rejected(client, signing_key, overrides):
    res = get_me(client, make_token(signing_key, **overrides))
    assert res.status_code == 401
    assert res["Content-Type"] == "application/problem+json"


def test_token_signed_by_another_key_is_rejected(client, signing_key, db):
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    assert get_me(client, make_token(other)).status_code == 401


def test_no_token_is_401(client, db):
    res = client.get("/api/v1/me/")
    assert res.status_code == 401
    assert res.json()["type"].endswith("/not-authenticated")


def test_first_login_links_user_created_by_django(client, signing_key):
    seeded = User.objects.create(username="wanjiku")
    assert get_me(client, make_token(signing_key)).status_code == 200
    seeded.refresh_from_db()
    assert seeded.idp_subject == "kc-123"
    assert User.objects.count() == 1
