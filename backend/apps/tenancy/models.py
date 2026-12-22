from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django_fsm import ConcurrentTransitionMixin, FSMField, transition
from simple_history.models import HistoricalRecords

from apps.core.models import BaseModel, TenantScopedModel
from apps.messaging.models import ContactChannel


class Role(models.TextChoices):
    ADMIN = "admin", "Admin"
    INSTRUCTOR = "instructor", "Instructor"
    STAFF = "staff", "Staff"
    CLIENT = "client", "Client"


slug_validator = RegexValidator(r"^[a-z0-9](?:[a-z0-9-]{0,48}[a-z0-9])?$", "Lowercase letters, digits and hyphens.")

# A gym's site is <slug>.<platform domain>, so a slug can't be a subdomain the platform uses.
# Keep in step with frontend/src/lib/hosts.ts.
RESERVED_SLUGS = frozenset({"www", "api", "auth", "docs", "app", "admin", "mail", "static"})


def validate_not_reserved(value: str) -> None:
    if value in RESERVED_SLUGS:
        raise ValidationError("This name is reserved for the platform.", code="reserved")


class Gym(BaseModel):
    """A tenant. Not tenant-scoped itself: it *is* the scope."""

    name = models.CharField(max_length=120)
    slug = models.CharField(max_length=50, unique=True, validators=[slug_validator, validate_not_reserved])
    custom_domain = models.CharField(max_length=253, unique=True, null=True, blank=True)
    timezone = models.CharField(max_length=64, default="Africa/Nairobi")
    is_active = models.BooleanField(default=True)

    # Public profile, shown on the gym's public site. All optional.
    address = models.CharField(max_length=255, blank=True)
    phone = models.CharField(max_length=20, blank=True, help_text="E.164, e.g. +254712345678")
    opening_hours = models.TextField(blank=True, help_text="One line per day range, e.g. 'Mon – Sat 5 am – 10 pm'")
    tagline = models.CharField(max_length=160, blank=True, help_text="Short intro under the hero headline")

    # Plans: someone under this age (national ID or passport as proof) may use student plans.
    student_age_limit = models.PositiveSmallIntegerField(default=25)

    history = HistoricalRecords()

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return self.name

    def site_url(self, path: str = "/") -> str:
        """This gym's own site: <slug>.<web app host>, e.g. https://ironworks.dev.gymplatform.co.ke/enter."""
        app = urlsplit(settings.APP_BASE_URL)
        return f"{app.scheme}://{self.slug}.{app.netloc}{path}"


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
    campaign_sms = models.BooleanField(
        default=True, help_text="Whether they get the gym's news (campaigns) by SMS. Service SMS always go."
    )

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

    # Activation happens when the person sets their password through their invitation
    # link (or straight away for someone who already has an account), so no role
    # permission is required here.
    @transition(field=state, source=State.INVITED, target=State.ACTIVE)
    def activate(self, *, by: object = None, reason: str = "") -> None:
        pass

    @transition(field=state, source=State.ACTIVE, target=State.DEACTIVATED, permission=_requires_admin_not_self)
    def deactivate(self, *, by: object = None, reason: str = "") -> None:
        pass

    @transition(field=state, source=State.DEACTIVATED, target=State.ACTIVE, permission=_requires_admin)
    def reactivate(self, *, by: object = None, reason: str = "") -> None:
        pass


class Invitation(TenantScopedModel):
    """A set-password link sent to someone an admin onboarded.

    Only a SHA-256 hash of the link's token is stored, so the database never holds a
    usable link. Each link works once and expires after `INVITATION_TTL_HOURS`.

    State machine:

        pending --accept--> accepted
        pending --revoke--> revoked      (a newer link was sent)

    "Expired" is not stored: it is a pending invitation past `expires_at`.
    """

    class State(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        REVOKED = "revoked", "Revoked"

    membership = models.ForeignKey(GymMembership, on_delete=models.CASCADE, related_name="invitations")
    channel = models.CharField(max_length=10, choices=ContactChannel.choices)
    recipient = models.CharField(max_length=254)
    token_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    sent_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    state = FSMField(default=State.PENDING, choices=State.choices, protected=True)

    history = HistoricalRecords()

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Invitation for {self.membership_id} by {self.channel} ({self.state})"

    @property
    def is_expired(self) -> bool:
        from django.utils import timezone

        return self.state == self.State.PENDING and self.expires_at <= timezone.now()

    @property
    def display_state(self) -> str:
        """What people see: pending, expired, accepted or revoked."""
        return "expired" if self.is_expired else self.state

    @transition(field=state, source=State.PENDING, target=State.ACCEPTED)
    def accept(self, *, by: object = None, reason: str = "") -> None:
        pass

    @transition(field=state, source=State.PENDING, target=State.REVOKED)
    def revoke(self, *, by: object = None, reason: str = "") -> None:
        pass
