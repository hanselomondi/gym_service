from __future__ import annotations

import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """A person who can log in. Identity lives in the OIDC provider (Keycloak).

    `idp_subject` is the token's `sub` claim and the only link to the provider.
    Roles are per gym, in `tenancy.GymMembership`, not on the user.
    Family dependants who only use the door are not users (Phase 1: `Person`).
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    idp_subject = models.CharField(max_length=255, unique=True, null=True, blank=True)
    phone_number = models.CharField(max_length=20, blank=True, help_text="E.164, e.g. +254712345678")

    # Set per request from the token's realm roles; never stored.
    is_platform_admin: bool = False

    def __str__(self) -> str:
        return self.get_full_name() or self.username
