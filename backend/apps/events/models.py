"""Events: a hike, a talk, or a month-long challenge, and who's going.

An **Event** runs from `starts_at` to `ends_at`, which can be hours or weeks apart. It may
limit how many people can go (`capacity`) and may cost something (`price_kes`).

    draft --publish--> published --cancel--> cancelled
    draft --cancel--> cancelled

An **EventRegistration** is one person's spot. Free events go straight to `going`. A paid
spot waits for its payment and is held meanwhile, so the last spot can't be sold twice:

    awaiting_payment --confirm--> going --cancel--> cancelled
    awaiting_payment --lapse--> lapsed --retake--> going   (money arrived late, spot free)
    awaiting_payment --cancel--> cancelled

Only people with an active membership can register. A member who cancels a paid spot gets
no refund; when staff cancel a spot or the whole event, the payment is owed back
(`PaymentState.REFUND_DUE`). See `services`.
"""

from __future__ import annotations

from typing import Any

from django.db import models
from django.utils import timezone
from django_fsm import ConcurrentTransitionMixin, FSMField, transition
from simple_history.models import HistoricalRecords

from apps.core.fsm import requires_role
from apps.core.models import TenantScopedModel
from apps.tenancy.models import Role

_admin = requires_role(Role.ADMIN)
_staff = requires_role(Role.ADMIN, Role.STAFF)


def _system_only(instance: Any, user: Any) -> bool:
    """For transitions only services run (a payment settling), never a person."""
    return False


def _not_ended(event: Any) -> bool:
    return event.ends_at > timezone.now()


def _event_not_ended(registration: Any) -> bool:
    return _not_ended(registration.event)


class EventState(models.TextChoices):
    DRAFT = "draft", "Draft"
    PUBLISHED = "published", "Published"
    CANCELLED = "cancelled", "Cancelled"


class RegistrationState(models.TextChoices):
    AWAITING_PAYMENT = "awaiting_payment", "Waiting for payment"
    GOING = "going", "Going"
    CANCELLED = "cancelled", "Cancelled"
    LAPSED = "lapsed", "Payment didn't go through"


# Registrations that hold a spot.
LIVE_REGISTRATION_STATES = [RegistrationState.AWAITING_PAYMENT, RegistrationState.GOING]


class Event(ConcurrentTransitionMixin, TenantScopedModel):
    title = models.CharField(max_length=80)
    description = models.TextField(blank=True, max_length=2000)
    location = models.CharField(max_length=120, blank=True, help_text="Where to meet, e.g. Ngong Hills gate.")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    registration_closes_at = models.DateTimeField(
        null=True, blank=True, help_text="Empty: when the event starts. Later lets a challenge take people part-way."
    )
    capacity = models.PositiveIntegerField(null=True, blank=True, help_text="Most people who can go. Empty: no limit.")
    price_kes = models.PositiveIntegerField(default=0, help_text="0 for a free event.")
    is_featured = models.BooleanField(default=False, help_text="Shown large on the gym's public site.")
    state = FSMField(default=EventState.DRAFT, choices=EventState.choices, protected=True)

    history = HistoricalRecords()

    class Meta:
        ordering = ["starts_at"]
        constraints = [
            models.CheckConstraint(condition=models.Q(state__in=EventState.values), name="event_state_valid"),
            models.CheckConstraint(condition=models.Q(ends_at__gt=models.F("starts_at")), name="event_times_ordered"),
            models.CheckConstraint(
                condition=models.Q(registration_closes_at__isnull=True)
                | models.Q(registration_closes_at__lte=models.F("ends_at")),
                name="event_registration_closes_by_end",
            ),
            models.CheckConstraint(
                condition=models.Q(capacity__isnull=True) | models.Q(capacity__gte=1), name="event_capacity_positive"
            ),
        ]
        indexes = [models.Index(fields=["gym", "state", "ends_at"])]

    def __str__(self) -> str:
        return f"{self.title} {self.starts_at:%Y-%m-%d}"

    @property
    def is_free(self) -> bool:
        return self.price_kes == 0

    @property
    def closes_at(self) -> Any:
        return self.registration_closes_at or self.starts_at

    @transition(
        field=state, source=EventState.DRAFT, target=EventState.PUBLISHED, permission=_admin, conditions=[_not_ended]
    )
    def publish(self, *, by: object = None, reason: str = "") -> None:
        """Members and the public site can see it, and members can register."""

    @transition(
        field=state,
        source=[EventState.DRAFT, EventState.PUBLISHED],
        target=EventState.CANCELLED,
        permission=_admin,
        conditions=[_not_ended],
    )
    def cancel(self, *, by: object = None, reason: str = "") -> None:
        """Run through `services.cancel_event`, which also cancels every spot and owes refunds."""


class EventRegistration(ConcurrentTransitionMixin, TenantScopedModel):
    event = models.ForeignKey(Event, on_delete=models.PROTECT, related_name="registrations")
    member = models.ForeignKey("tenancy.GymMembership", on_delete=models.PROTECT, related_name="+")
    price_kes = models.PositiveIntegerField(help_text="The event's price when they registered.")
    state = FSMField(default=RegistrationState.GOING, choices=RegistrationState.choices, protected=True)

    history = HistoricalRecords()

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(state__in=RegistrationState.values), name="registration_state_valid"
            ),
            models.UniqueConstraint(
                fields=["event", "member"],
                condition=models.Q(state__in=LIVE_REGISTRATION_STATES),
                name="one_live_registration_per_person",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.member_id} at {self.event_id} ({self.state})"

    @transition(
        field=state, source=RegistrationState.AWAITING_PAYMENT, target=RegistrationState.GOING, permission=_system_only
    )
    def confirm(self, *, by: object = None, reason: str = "") -> None:
        """The payment went through."""

    @transition(
        field=state, source=RegistrationState.AWAITING_PAYMENT, target=RegistrationState.LAPSED, permission=_system_only
    )
    def lapse(self, *, by: object = None, reason: str = "") -> None:
        """The payment failed or was never answered; the spot is free again."""

    @transition(field=state, source=RegistrationState.LAPSED, target=RegistrationState.GOING, permission=_system_only)
    def retake(self, *, by: object = None, reason: str = "") -> None:
        """M-Pesa confirmed after the spot had lapsed, and a spot was still free."""

    @transition(
        field=state,
        source=LIVE_REGISTRATION_STATES,
        target=RegistrationState.CANCELLED,
        permission=_staff,
        conditions=[_event_not_ended],
    )
    def cancel(self, *, by: object = None, reason: str = "") -> None:
        """Run through `services.cancel_registration`. Members cancel their own from the app."""
