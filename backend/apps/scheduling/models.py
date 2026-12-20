"""The gym's week: coached classes and staff shifts.

A weekly class or shift is a `Series` (every Tuesday 06:00, 45 minutes). The series
generates one `ScheduleItem` per week, up to WEEKS_AHEAD ahead; a scheduled job keeps
that window filled. A one-off is an item with no series.

    scheduled ──cancel──▶ cancelled ──reinstate──▶ scheduled

Clashes: one person can't have two classes, or two shifts, at the same time. A class
inside the same person's shift is fine (a coach on the floor teaches a class). The
database enforces it with an exclusion constraint; `services` checks first, to say which
item it clashes with.

Times are stored in UTC and shown in the gym's time zone. A series keeps its local wall
time, so a class at 06:00 stays at 06:00.
"""

from __future__ import annotations

from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import RangeOperators
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone
from django_fsm import ConcurrentTransitionMixin, FSMField, transition
from simple_history.models import HistoricalRecords

from apps.core.fsm import requires_role
from apps.core.models import TenantScopedModel
from apps.tenancy.models import Role

_admin = requires_role(Role.ADMIN)

# How far ahead weekly items exist, and how far ahead anything can be scheduled.
WEEKS_AHEAD = 12


def _not_started(item: models.Model) -> bool:
    """Past classes and shifts are history: they don't change."""
    return item.starts_at > timezone.now()  # type: ignore[attr-defined]


class ClassTypeState(models.TextChoices):
    ACTIVE = "active", "Active"
    RETIRED = "retired", "Retired"


class ItemKind(models.TextChoices):
    CLASS = "class", "Class"
    SHIFT = "shift", "Shift"


class ItemState(models.TextChoices):
    SCHEDULED = "scheduled", "Scheduled"
    CANCELLED = "cancelled", "Cancelled"


class Weekday(models.IntegerChoices):
    MONDAY = 0, "Monday"
    TUESDAY = 1, "Tuesday"
    WEDNESDAY = 2, "Wednesday"
    THURSDAY = 3, "Thursday"
    FRIDAY = 4, "Friday"
    SATURDAY = 5, "Saturday"
    SUNDAY = 6, "Sunday"


class TstzRange(models.Func):
    function = "TSTZRANGE"
    output_field = models.DateTimeField()  # only used inside the constraint


class ClassType(ConcurrentTransitionMixin, TenantScopedModel):
    """A kind of class the gym runs (Strength, HIIT, Boxing). The public site lists them."""

    name = models.CharField(max_length=60)
    description = models.CharField(max_length=300, blank=True, help_text="Shown on the gym's public site.")
    minutes = models.PositiveSmallIntegerField(default=60, help_text="Usual length; each class can differ.")
    state = FSMField(default=ClassTypeState.ACTIVE, choices=ClassTypeState.choices, protected=True)

    history = HistoricalRecords()

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(Lower("name"), "gym", name="uniq_class_type_name_per_gym"),
            models.CheckConstraint(condition=models.Q(state__in=ClassTypeState.values), name="class_type_state_valid"),
            models.CheckConstraint(
                condition=models.Q(minutes__gte=5, minutes__lte=600), name="class_type_minutes_range"
            ),
        ]

    def __str__(self) -> str:
        return self.name

    @transition(field=state, source=ClassTypeState.ACTIVE, target=ClassTypeState.RETIRED, permission=_admin)
    def retire(self, *, by: object = None, reason: str = "") -> None:
        """No new classes of this type. Classes already scheduled stay."""

    @transition(field=state, source=ClassTypeState.RETIRED, target=ClassTypeState.ACTIVE, permission=_admin)
    def reinstate(self, *, by: object = None, reason: str = "") -> None:
        pass


class _Slot(TenantScopedModel):
    """What a series and its items share."""

    kind = models.CharField(max_length=10, choices=ItemKind.choices)
    class_type = models.ForeignKey(
        ClassType, null=True, blank=True, on_delete=models.PROTECT, related_name="+", help_text="Classes only."
    )
    title = models.CharField(max_length=60, blank=True, help_text='Shifts only, e.g. "Floor shift".')
    person = models.ForeignKey(
        "tenancy.GymMembership",
        on_delete=models.PROTECT,
        related_name="+",
        help_text="The instructor of a class, or the person on a shift.",
    )

    class Meta:
        abstract = True

    @property
    def name(self) -> str:
        return self.class_type.name if self.class_type_id else self.title  # type: ignore[union-attr]


class Series(_Slot):
    """Every week on `weekday` at `start_time` (gym time), from `starts_on` until `ends_on`."""

    weekday = models.PositiveSmallIntegerField(choices=Weekday.choices)
    start_time = models.TimeField()
    minutes = models.PositiveSmallIntegerField()
    starts_on = models.DateField()
    ends_on = models.DateField(null=True, blank=True, help_text="Last day, inclusive. Empty: keeps repeating.")

    history = HistoricalRecords()

    class Meta:
        verbose_name_plural = "series"
        constraints = [
            models.CheckConstraint(condition=models.Q(kind__in=ItemKind.values), name="series_kind_valid"),
            models.CheckConstraint(condition=models.Q(weekday__lte=6), name="series_weekday_valid"),
            models.CheckConstraint(condition=models.Q(minutes__gte=5, minutes__lte=1440), name="series_minutes_range"),
            models.CheckConstraint(
                condition=models.Q(ends_on__isnull=True) | models.Q(ends_on__gte=models.F("starts_on")),
                name="series_dates_ordered",
            ),
            models.CheckConstraint(
                condition=models.Q(kind=ItemKind.CLASS, class_type__isnull=False)
                | models.Q(kind=ItemKind.SHIFT, class_type__isnull=True),
                name="series_class_has_type",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} every {self.get_weekday_display()} {self.start_time:%H:%M}"


class ScheduleItem(ConcurrentTransitionMixin, _Slot):
    """One class or shift on one day."""

    series = models.ForeignKey(Series, null=True, blank=True, on_delete=models.PROTECT, related_name="items")
    occurs_on = models.DateField(
        help_text="The day it belongs to in its series (gym time), even if moved to another day."
    )
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    state = FSMField(default=ItemState.SCHEDULED, choices=ItemState.choices, protected=True)

    history = HistoricalRecords()

    class Meta:
        ordering = ["starts_at"]
        constraints = [
            models.CheckConstraint(condition=models.Q(kind__in=ItemKind.values), name="item_kind_valid"),
            models.CheckConstraint(condition=models.Q(state__in=ItemState.values), name="item_state_valid"),
            models.CheckConstraint(condition=models.Q(ends_at__gt=models.F("starts_at")), name="item_times_ordered"),
            models.CheckConstraint(
                condition=models.Q(kind=ItemKind.CLASS, class_type__isnull=False)
                | models.Q(kind=ItemKind.SHIFT, class_type__isnull=True),
                name="item_class_has_type",
            ),
            models.UniqueConstraint(fields=["series", "occurs_on"], name="uniq_item_per_series_day"),
            ExclusionConstraint(
                name="no_double_booking",
                expressions=[
                    ("person", RangeOperators.EQUAL),
                    ("kind", RangeOperators.EQUAL),
                    (TstzRange("starts_at", "ends_at"), RangeOperators.OVERLAPS),
                ],
                condition=models.Q(state=ItemState.SCHEDULED),
            ),
        ]
        indexes = [models.Index(fields=["gym", "starts_at"])]

    def __str__(self) -> str:
        return f"{self.name} {self.starts_at:%Y-%m-%d %H:%M}"

    @property
    def minutes(self) -> int:
        return int((self.ends_at - self.starts_at).total_seconds() // 60)

    @transition(
        field=state,
        source=ItemState.SCHEDULED,
        target=ItemState.CANCELLED,
        permission=_admin,
        conditions=[_not_started],
    )
    def cancel(self, *, by: object = None, reason: str = "") -> None:
        """Just this day. Stopping a weekly class or shift is `services.stop_repeating`."""

    @transition(
        field=state,
        source=ItemState.CANCELLED,
        target=ItemState.SCHEDULED,
        permission=_admin,
        conditions=[_not_started],
    )
    def reinstate(self, *, by: object = None, reason: str = "") -> None:
        """Undo a cancellation. Refused if the person has been booked for that time since."""
