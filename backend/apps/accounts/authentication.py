"""OIDC bearer-token authentication (Keycloak in every environment).

Verifies the access token's signature against the provider's JWKS (cached),
plus `iss`, `aud` and `exp`, then finds or creates the local `User` by the
token's `sub`. Only standard OIDC claims are read here; provider-specific
claim locations are isolated in `claims.py`.
"""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import Any

import jwt
from django.conf import settings
from django.db import IntegrityError, transaction
from rest_framework import authentication, exceptions
from rest_framework.request import Request

from .claims import platform_roles
from .models import User

logger = logging.getLogger(__name__)


class SigningKeyResolver:
    """Finds the public key for a token. Swappable in tests."""

    def __init__(self, jwks_url: str) -> None:
        self._client = jwt.PyJWKClient(jwks_url, cache_keys=True, lifespan=3600, timeout=5)

    def key_for(self, token: str) -> Any:
        return self._client.get_signing_key_from_jwt(token).key


@lru_cache(maxsize=1)
def get_key_resolver() -> SigningKeyResolver:
    return SigningKeyResolver(settings.OIDC_JWKS_URL)


def decode_token(token: str) -> dict[str, Any]:
    try:
        key = get_key_resolver().key_for(token)
        return jwt.decode(
            token,
            key=key,
            algorithms=["RS256", "ES256"],
            audience=settings.OIDC_AUDIENCE,
            issuer=settings.OIDC_ISSUER,
            leeway=30,
            options={"require": ["exp", "iat", "sub", "iss", "aud"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise exceptions.AuthenticationFailed("Access token has expired.") from exc
    except (jwt.PyJWTError, jwt.PyJWKClientError) as exc:
        logger.info("Rejected access token: %s", exc)
        raise exceptions.AuthenticationFailed("Access token is not valid.") from exc


def sync_user(claims: dict[str, Any]) -> User:
    """Create or update the local user for a token's `sub`."""
    subject = claims["sub"]
    fields = {
        "email": claims.get("email", "") or "",
        "first_name": claims.get("given_name", "") or "",
        "last_name": claims.get("family_name", "") or "",
        "phone_number": claims.get("phone_number", "") or "",
    }
    user = User.objects.filter(idp_subject=subject).first()
    username = claims.get("preferred_username") or subject
    if user is None:
        # Link a user that Django created first (seed data, or admin onboarding
        # before the person's first login). Self-registration is off in the IdP,
        # so a username there was issued by us.
        user = User.objects.filter(username=username, idp_subject__isnull=True).first()
        if user is not None:
            user.idp_subject = subject
            user.save(update_fields=["idp_subject"])
    if user is None:
        try:
            with transaction.atomic():
                user = User.objects.create(
                    idp_subject=subject,
                    username=username,
                    **fields,
                )
        except IntegrityError:  # concurrent first request, or a username clash
            user = User.objects.filter(idp_subject=subject).first()
            if user is None:
                user = User.objects.create(idp_subject=subject, username=subject, **fields)
    else:
        changed = [name for name, value in fields.items() if value and getattr(user, name) != value]
        if changed:
            for name in changed:
                setattr(user, name, fields[name])
            user.save(update_fields=changed)
    return user


class OIDCAuthentication(authentication.BaseAuthentication):
    keyword = "Bearer"

    def authenticate(self, request: Request) -> tuple[User, dict[str, Any]] | None:
        header = authentication.get_authorization_header(request).decode("latin-1")
        if not header:
            return None
        parts = header.split()
        if parts[0].lower() != self.keyword.lower():
            return None
        if len(parts) != 2:
            raise exceptions.AuthenticationFailed("Authorization header must be 'Bearer <token>'.")

        claims = decode_token(parts[1])
        user = sync_user(claims)
        if not user.is_active:
            raise exceptions.AuthenticationFailed("This account is disabled.")
        user.is_platform_admin = settings.OIDC_PLATFORM_ADMIN_ROLE in platform_roles(claims)
        return user, claims

    def authenticate_header(self, request: Request) -> str:
        return f'{self.keyword} realm="api"'
