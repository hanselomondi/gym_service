"""Visit requests: someone who isn't a member yet asks to come and see the gym.

They ask on the gym's public site for a day and a part of the day. An admin confirms an
exact time, and the visitor gets an SMS; or declines, and the visitor gets an SMS saying
so. After the visit the admin records whether they came.

    new ──confirm──▶ confirmed ──visited──▶ visited
     │                 │  ▲
     │                 │  └─confirm (a new time, another SMS)
     │                 ├──no_show──▶ no_show     (once the time has passed)
     ├──decline────────┴──decline──▶ declined
     └──expire──▶ expired     (the day passed with no answer; run by expire_visit_requests)

    new|confirmed|visited|no_show|expired ──join──▶ joined
        (they were onboarded as a member: from the request's "Onboard as member", or with
        the same phone number within JOIN_WINDOW_DAYS; run by onboarding, never by hand)

Transitions only change state. The SMS are sent by `services`, after the change commits.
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


def _system_only(instance: Any, user: Any) -> bool:
    """For transitions only scheduled jobs run, never a person."""
    return False


def _time_has_passed(instance: Any) -> bool:
    return instance.visit_at is not None and instance.visit_at <= timezone.now()


class PartOfDay(models.TextChoices):
    MORNING = "morning", "Morning"
    AFTERNOON = "afternoon", "Afternoon"
    EVENING = "evening", "Evening"


class VisitState(models.TextChoices):
    NEW = "new", "New"
    CONFIRMED = "confirmed", "Confirmed"
    VISITED = "visited", "Visited"
    DECLINED = "declined", "Declined"
    NO_SHOW = "no_show", "No-show"
    EXPIRED = "expired", "Expired"
    JOINED = "joined", "Joined"


# Waiting for the gym or for the visit: a phone number can have one of these per gym.
OPEN_STATES = (VisitState.NEW, VisitState.CONFIRMED)
CLOSED_STATES = (VisitState.DECLINED, VisitState.NO_SHOW, VisitState.EXPIRED, VisitState.JOINED)
# Requests that can still turn into a member. A declined request can't: the gym said no.
JOINABLE_STATES = (
    VisitState.NEW,
    VisitState.CONFIRMED,
    VisitState.VISITED,
    VisitState.NO_SHOW,
    VisitState.EXPIRED,
)
# States that only make sense with a confirmed time.
TIMED_STATES = (VisitState.CONFIRMED, VisitState.VISITED, VisitState.NO_SHOW)


class VisitRequest(ConcurrentTransitionMixin, TenantScopedModel):
    name = models.CharField(max_length=80)
    phone_number = models.CharField(max_length=20, help_text="E.164, e.g. +254712345678")
    preferred_day = models.DateField(help_text="The day the visitor asked for, in the gym's time zone.")
    part_of_day = models.CharField(max_length=10, choices=PartOfDay.choices)
    state = FSMField(default=VisitState.NEW, choices=VisitState.choices, protected=True)
    visit_at = models.DateTimeField(null=True, blank=True, help_text="The time the gym confirmed.")
    membership = models.ForeignKey(
        "tenancy.GymMembership",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="visit_requests",
        help_text="The membership they joined with (state `joined`).",
    )

    history = HistoricalRecords()

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["gym", "phone_number"],
                condition=models.Q(state__in=OPEN_STATES),
                name="one_open_visit_per_phone",
            ),
            models.CheckConstraint(condition=models.Q(state__in=VisitState.values), name="visit_state_valid"),
            models.CheckConstraint(
                condition=models.Q(part_of_day__in=PartOfDay.values), name="visit_part_of_day_valid"
            ),
            models.CheckConstraint(
                condition=~models.Q(state__in=TIMED_STATES) | models.Q(visit_at__isnull=False),
                name="visit_confirmed_has_time",
            ),
            models.CheckConstraint(
                condition=~models.Q(state=VisitState.JOINED) | models.Q(membership__isnull=False),
                name="visit_joined_has_membership",
            ),
        ]
        indexes = [models.Index(fields=["gym", "state", "created_at"])]

    def __str__(self) -> str:
        return f"{self.name} ({self.state})"

    @property
    def first_name(self) -> str:
        return self.name.split()[0] if self.name.split() else self.name

    @transition(field=state, source=list(OPEN_STATES), target=VisitState.CONFIRMED, permission=_admin)
    def confirm(self, *, by: object = None, reason: str = "") -> None:
        """Book the visit for `visit_at`, which the service sets first."""

    @transition(field=state, source=list(OPEN_STATES), target=VisitState.DECLINED, permission=_admin)
    def decline(self, *, by: object = None, reason: str = "") -> None:
        pass

    @transition(field=state, source=VisitState.CONFIRMED, target=VisitState.VISITED, permission=_admin)
    def visited(self, *, by: object = None, reason: str = "") -> None:
        pass

    @transition(
        field=state,
        source=VisitState.CONFIRMED,
        target=VisitState.NO_SHOW,
        permission=_admin,
        conditions=[_time_has_passed],
    )
    def no_show(self, *, by: object = None, reason: str = "") -> None:
        pass

    @transition(field=state, source=VisitState.NEW, target=VisitState.EXPIRED, permission=_system_only)
    def expire(self, *, by: object = None, reason: str = "") -> None:
        pass

    @transition(field=state, source=list(JOINABLE_STATES), target=VisitState.JOINED, permission=_system_only)
    def join(self, *, by: object = None, reason: str = "") -> None:
        """They became a member; the service sets `membership` first."""
