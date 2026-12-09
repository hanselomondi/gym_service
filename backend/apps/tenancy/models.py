from __future__ import annotations

from typing import Any

from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from django_fsm import ConcurrentTransitionMixin, FSMField, transition
from simple_history.models import HistoricalRecords

from apps.core.models import BaseModel, TenantScopedModel


class Role(models.TextChoices):
    ADMIN = "admin", "Admin"
    INSTRUCTOR = "instructor", "Instructor"
    STAFF = "staff", "Staff"
    CLIENT = "client", "Client"


slug_validator = RegexValidator(r"^[a-z0-9](?:[a-z0-9-]{0,48}[a-z0-9])?$", "Lowercase letters, digits and hyphens.")


class Gym(BaseModel):
    """A tenant. Not tenant-scoped itself: it *is* the scope."""

    name = models.CharField(max_length=120)
    slug = models.CharField(max_length=50, unique=True, validators=[slug_validator])
    custom_domain = models.CharField(max_length=253, unique=True, null=True, blank=True)
    timezone = models.CharField(max_length=64, default="Africa/Nairobi")
    is_active = models.BooleanField(default=True)

    # Public profile, shown on the gym's public site. All optional.
    address = models.CharField(max_length=255, blank=True)
    phone = models.CharField(max_length=20, blank=True, help_text="E.164, e.g. +254712345678")
    opening_hours = models.TextField(blank=True, help_text="One line per day range, e.g. 'Mon – Sat 5 am – 10 pm'")
    tagline = models.CharField(max_length=160, blank=True, help_text="Short intro under the hero headline")

    history = HistoricalRecords()

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name


def _requires_admin(instance: Any, user: Any) -> bool:
    from apps.core.fsm import requires_role

    return requires_role(Role.ADMIN)(instance, user)


def _requires_admin_not_self(instance: Any, user: Any) -> bool:
    """Admins cannot deactivate their own membership, so a gym can't lose its last admin by accident."""
    return instance.user_id != getattr(user, "pk", None) and _requires_admin(instance, user)


class GymMembership(ConcurrentTransitionMixin, TenantScopedModel):
    """A user's role in one gym. One person can hold different roles in different gyms.

    State machine (account lifecycle in this gym):

        invited --activate--> active --deactivate--> deactivated --reactivate--> active
    """

    class State(models.TextChoices):
        INVITED = "invited", "Invited"
        ACTIVE = "active", "Active"
        DEACTIVATED = "deactivated", "Deactivated"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="gym_memberships")
    role = models.CharField(max_length=20, choices=Role.choices)
    state = FSMField(default=State.INVITED, choices=State.choices, protected=True)

    history = HistoricalRecords()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["gym", "user"], name="uniq_membership_per_gym"),
            models.CheckConstraint(
                condition=models.Q(state__in=["invited", "active", "deactivated"]), name="membership_state_valid"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user} @ {self.gym_id} ({self.role}, {self.state})"

    # Activation is triggered by the person themselves through the activation
    # link (Phase 1), so no role permission is required here.
    @transition(field=state, source=State.INVITED, target=State.ACTIVE)
    def activate(self, *, by: object = None, reason: str = "") -> None:
        pass

    @transition(field=state, source=State.ACTIVE, target=State.DEACTIVATED, permission=_requires_admin_not_self)
    def deactivate(self, *, by: object = None, reason: str = "") -> None:
        pass

    @transition(field=state, source=State.DEACTIVATED, target=State.ACTIVE, permission=_requires_admin)
    def reactivate(self, *, by: object = None, reason: str = "") -> None:
        pass
