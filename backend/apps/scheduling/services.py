"""Adding, changing and cancelling classes and shifts; keeping weekly ones filled in.

Every function runs inside the current gym's tenant context (the API's request, or
`tenant_context.use_gym` in jobs).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import status

from apps.core import tenant_context
from apps.core.api.errors import ProblemError
from apps.notifications import audiences
from apps.notifications.models import Audience, NotificationKind
from apps.notifications.services import notify
from apps.subscriptions.services import gym_today
from apps.tenancy.models import Gym, GymMembership, Role

from .models import WEEKS_AHEAD, ClassType, ClassTypeState, ItemKind, ItemState, ScheduleItem, Series

logger = logging.getLogger(__name__)

# Who can be booked for what.
ROLES_FOR = {
    ItemKind.CLASS: {Role.INSTRUCTOR, Role.ADMIN},
    ItemKind.SHIFT: {Role.STAFF, Role.INSTRUCTOR, Role.ADMIN},
}


class ScheduleClash(ProblemError):
    status_code = status.HTTP_409_CONFLICT
    code = "schedule-clash"
    title = "That clashes with something already on the schedule"
    default_detail = "The person already has a class or shift then."


class OutsideScheduleWindow(ProblemError):
    status_code = status.HTTP_400_BAD_REQUEST
    code = "outside-schedule-window"
    title = "Choose a time from now up to 12 weeks ahead"
    default_detail = f"Classes and shifts can be scheduled from now up to {WEEKS_AHEAD} weeks ahead."


class CannotBeBooked(ProblemError):
    status_code = status.HTTP_400_BAD_REQUEST
    code = "cannot-be-booked"
    title = "They can't be booked for this"
    default_detail = "Classes are taught by instructors or admins; shifts are for staff, instructors or admins."


class ClassTypeRetired(ProblemError):
    status_code = status.HTTP_400_BAD_REQUEST
    code = "class-type-retired"
    title = "That class type is retired"
    default_detail = "Reinstate it, or choose another class type."


class AlreadyStarted(ProblemError):
    status_code = status.HTTP_409_CONFLICT
    code = "schedule-item-started"
    title = "It has already started"
    default_detail = "Past classes and shifts don't change."


class NotRepeating(ProblemError):
    status_code = status.HTTP_409_CONFLICT
    code = "not-repeating"
    title = "It doesn't repeat"
    default_detail = "This is a one-off: change or cancel just this one."


@dataclass(frozen=True)
class Slot:
    """What is scheduled, without when."""

    kind: str
    person: GymMembership
    minutes: int
    class_type: ClassType | None = None
    title: str = ""


# --- Time helpers -----------------------------------------------------------------------


def _tz(gym: Gym) -> ZoneInfo:
    return ZoneInfo(gym.timezone)


def last_schedulable_day(gym: Gym) -> date:
    return gym_today(gym) + timedelta(weeks=WEEKS_AHEAD)


def _check_when(gym: Gym, starts_at: datetime) -> None:
    if starts_at <= timezone.now() or starts_at.astimezone(_tz(gym)).date() > last_schedulable_day(gym):
        raise OutsideScheduleWindow()


def _when(gym: Gym, starts_at: datetime) -> str:
    return f"{starts_at.astimezone(_tz(gym)):%a %-d %b, %H:%M}"


def _weekly(gym: Gym, starts_at: datetime) -> str:
    return f"{starts_at.astimezone(_tz(gym)):%A}s"


def _day(day: date) -> str:
    return f"{day:%a %-d %b}"


# --- Telling people ----------------------------------------------------------------------

MEMBERS_NOTICE_DAYS = 7


def _announce(item: ScheduleItem, *, title: str, body: str, staff: list[GymMembership]) -> None:
    """Tell the staff involved, and, for a class in the coming week, every member with an
    active plan. Inbox and push only: changes never cost SMS."""
    gym = item.gym
    kind = NotificationKind.CLASS_CHANGE if item.kind == ItemKind.CLASS else NotificationKind.SHIFT_CHANGE
    people = list({p.pk: p for p in staff}.values())
    notify(gym=gym, users=[p.user for p in people], kind=kind, title=title, body=body, link="/staff")
    if item.kind == ItemKind.CLASS and item.starts_at <= timezone.now() + timedelta(days=MEMBERS_NOTICE_DAYS):
        members = audiences.resolve(gym, audiences.Target(Audience.ACTIVE_MEMBERS))
        notify(gym=gym, users=[m.user for m in members], kind=kind, title=title, body=body, link="/me/classes")


def _what_changed(before: dict[str, Any], item: ScheduleItem, *, weekly: bool) -> str:
    gym = item.gym
    parts = []
    if before["name"] != item.name:
        parts.append(f"It's now {item.name}.")
    if before["starts_at"] != item.starts_at:
        when = f"{item.starts_at.astimezone(_tz(gym)):%H:%M}" if weekly else _when(gym, item.starts_at)
        parts.append(f"It now starts {when}.")
    if before["minutes"] != item.minutes:
        parts.append(f"It now runs {item.minutes} minutes.")
    if before["person"] != item.person_id:
        parts.append(f"It's now with {item.person.user.first_name}.")
    return " ".join(parts)


def _snapshot(item: ScheduleItem) -> dict[str, Any]:
    return {"name": item.name, "starts_at": item.starts_at, "minutes": item.minutes, "person": item.person_id}


# --- Checks -----------------------------------------------------------------------------


def _check_slot(slot: Slot) -> None:
    if slot.kind == ItemKind.CLASS and slot.class_type is None:
        raise ClassTypeRetired("Choose a class type.")
    if slot.class_type is not None and slot.class_type.state != ClassTypeState.ACTIVE:
        raise ClassTypeRetired()
    if slot.person.state != GymMembership.State.ACTIVE or slot.person.role not in ROLES_FOR[ItemKind(slot.kind)]:
        raise CannotBeBooked()


def _clash(gym: Gym, slot: Slot, times: list[tuple[datetime, datetime]], *, ignore: list[Any]) -> None:
    """Raise if the person already has a scheduled item of the same kind overlapping any of `times`."""
    overlap = Q()
    for start, end in times:
        overlap |= Q(starts_at__lt=end, ends_at__gt=start)
    clash = (
        ScheduleItem.objects.filter(person=slot.person, kind=slot.kind, state=ItemState.SCHEDULED)
        .filter(overlap)
        .exclude(pk__in=ignore)
        .select_related("class_type", "person__user")
        .first()
    )
    if clash is not None:
        who = clash.person.user.first_name or clash.person.user.username
        raise ScheduleClash(f"{who} already has {clash.name} on {_when(gym, clash.starts_at)}.")


# --- Weekly series ----------------------------------------------------------------------


def _occurrences(series: Series, tz: ZoneInfo, first: date, last: date) -> list[tuple[date, datetime, datetime]]:
    """The series' days from `first` to `last` (inclusive), with their start and end."""
    first = max(first, series.starts_on)
    if series.ends_on is not None:
        last = min(last, series.ends_on)
    day = first + timedelta(days=(series.weekday - first.weekday()) % 7)
    found = []
    while day <= last:
        start = datetime.combine(day, series.start_time, tzinfo=tz)
        found.append((day, start, start + timedelta(minutes=series.minutes)))
        day += timedelta(weeks=1)
    return found


def _fill(series: Series, *, first: date, skip_clashes: bool = False) -> list[ScheduleItem]:
    """Create the series' missing items from `first` up to the schedule window's end."""
    gym = series.gym
    slot = Slot(series.kind, series.person, series.minutes, series.class_type, series.title)
    have = set(series.items.values_list("occurs_on", flat=True))
    due = [o for o in _occurrences(series, _tz(gym), first, last_schedulable_day(gym)) if o[0] not in have]
    due = [o for o in due if o[1] > timezone.now()]
    if not skip_clashes:
        _clash(gym, slot, [(start, end) for _, start, end in due], ignore=[])
    created = []
    for day, start, end in due:
        if skip_clashes:
            try:
                _clash(gym, slot, [(start, end)], ignore=[])
            except ScheduleClash as clash:
                logger.warning("Skipped %s on %s: %s", series, day, clash.detail)
                continue
        created.append(
            ScheduleItem.objects.create(
                gym=gym,
                series=series,
                occurs_on=day,
                starts_at=start,
                ends_at=end,
                kind=series.kind,
                class_type=series.class_type,
                title=series.title,
                person=series.person,
            )
        )
    return created


def _start_series(gym: Gym, slot: Slot, starts_at: datetime) -> Series:
    local = starts_at.astimezone(_tz(gym))
    return Series.objects.create(
        gym=gym,
        kind=slot.kind,
        class_type=slot.class_type,
        title=slot.title,
        person=slot.person,
        weekday=local.weekday(),
        start_time=local.time().replace(tzinfo=None),
        minutes=slot.minutes,
        starts_on=local.date(),
    )


# --- Adding -----------------------------------------------------------------------------


@transaction.atomic
def add(gym: Gym, slot: Slot, *, starts_at: datetime, weekly: bool) -> ScheduleItem:
    """Schedule a class or shift once, or every week from `starts_at`. Returns the first one."""
    _check_slot(slot)
    _check_when(gym, starts_at)
    if weekly:
        series = _start_series(gym, slot, starts_at)
        item = _fill(series, first=series.starts_on)[0]
        when = f"{_weekly(gym, starts_at)} at {starts_at.astimezone(_tz(gym)):%H:%M}, from {_day(item.occurs_on)}"
    else:
        ends_at = starts_at + timedelta(minutes=slot.minutes)
        _clash(gym, slot, [(starts_at, ends_at)], ignore=[])
        item = ScheduleItem.objects.create(
            gym=gym,
            occurs_on=starts_at.astimezone(_tz(gym)).date(),
            starts_at=starts_at,
            ends_at=ends_at,
            kind=slot.kind,
            class_type=slot.class_type,
            title=slot.title,
            person=slot.person,
        )
        when = _when(gym, starts_at)
    notify(
        gym=gym,
        users=[slot.person.user],
        kind=NotificationKind.CLASS_CHANGE if slot.kind == ItemKind.CLASS else NotificationKind.SHIFT_CHANGE,
        title=f"You're on {item.name}",
        body=f"{when}, {slot.minutes} minutes.",
        link="/staff",
    )
    return item


# --- Changing ---------------------------------------------------------------------------


Scope = Literal["this", "following"]


@transaction.atomic
def change(item: ScheduleItem, *, scope: Scope, starts_at: datetime | None = None, **changes: Any) -> ScheduleItem:
    """Change one item, or it and every later one in its series (`scope="following"`).

    `changes` may hold `person`, `minutes`, `class_type` and `title`. Past items never
    change; for "following", the old series ends the day before and a new one starts.
    """
    gym = item.gym
    if item.starts_at <= timezone.now():
        raise AlreadyStarted()
    if scope == "following" and item.series_id is None:
        raise NotRepeating()
    slot = Slot(
        kind=item.kind,
        person=changes.get("person", item.person),
        minutes=changes.get("minutes", item.minutes),
        class_type=changes.get("class_type", item.class_type),
        title=changes.get("title", item.title),
    )
    starts_at = starts_at or item.starts_at
    _check_slot(slot)
    _check_when(gym, starts_at)

    before = _snapshot(item)
    old_person = item.person
    if scope == "this":
        if item.state == ItemState.SCHEDULED:
            _clash(gym, slot, [(starts_at, starts_at + timedelta(minutes=slot.minutes))], ignore=[item.pk])
        item.person, item.class_type, item.title = slot.person, slot.class_type, slot.title
        item.starts_at, item.ends_at = starts_at, starts_at + timedelta(minutes=slot.minutes)
        if item.series_id is None:  # a weekly one keeps its series day, even when moved
            item.occurs_on = starts_at.astimezone(_tz(gym)).date()
        item.save()
        changed = _what_changed(before, item, weekly=False)
        if changed and item.state == ItemState.SCHEDULED:
            title = f"{before['name']} on {_when(gym, before['starts_at'])} has changed"
            _announce(item, title=title, body=changed, staff=[old_person, item.person])
        return item

    _end_series(item.series, before=item.occurs_on)  # type: ignore[arg-type]  # checked above
    series = _start_series(gym, slot, starts_at)
    first = _fill(series, first=series.starts_on)[0]
    changed = _what_changed(before, first, weekly=True)
    if changed:
        title = f"{before['name']} on {_weekly(gym, before['starts_at'])} changes from {_day(first.occurs_on)}"
        _announce(first, title=title, body=changed, staff=[old_person, first.person])
    return first


def _end_series(series: Series, *, before: date) -> None:
    """Remove the series' items from `before` on, and end it the day before."""
    series.items.filter(occurs_on__gte=before).delete()
    if series.items.exists():
        series.ends_on = before - timedelta(days=1)
        series.save(update_fields=["ends_on", "updated_at"])
    else:
        series.delete()


@transaction.atomic
def stop_repeating(item: ScheduleItem) -> None:
    """Stop a weekly class or shift from `item`'s day on. Earlier ones stay as they were."""
    if item.series is None:
        raise NotRepeating()
    if item.starts_at <= timezone.now():
        raise AlreadyStarted()
    title = f"{item.name} on {_weekly(item.gym, item.starts_at)} stops from {_day(item.occurs_on)}"
    _end_series(item.series, before=item.occurs_on)
    _announce(item, title=title, body="It no longer repeats. Earlier ones went ahead as planned.", staff=[item.person])


def cancel(item: ScheduleItem, *, by: Any, reason: str = "") -> ScheduleItem:
    """Cancel just this day, and tell the people it affects."""
    item.cancel(by=by, reason=reason)
    item.save()
    body = f"{reason.strip().rstrip('.')}." if reason.strip() else "It's off, just this once."
    _announce(
        item, title=f"{item.name} on {_when(item.gym, item.starts_at)} is cancelled", body=body, staff=[item.person]
    )
    return item


def reinstate(item: ScheduleItem, *, by: Any, reason: str = "") -> ScheduleItem:
    """Undo a cancellation, unless the person has been booked for that time since."""
    slot = Slot(item.kind, item.person, item.minutes, item.class_type, item.title)
    _clash(item.gym, slot, [(item.starts_at, item.ends_at)], ignore=[item.pk])
    item.reinstate(by=by, reason=reason)
    item.save()
    _announce(
        item,
        title=f"{item.name} on {_when(item.gym, item.starts_at)} is back on",
        body="It goes ahead as planned.",
        staff=[item.person],
    )
    return item


# --- Scheduled job ----------------------------------------------------------------------


def extend_all() -> int:
    """Keep every weekly class and shift filled in WEEKS_AHEAD ahead, in all active gyms.

    For `run_scheduled_jobs`. A week that would clash is skipped and logged, not fatal.
    """
    created = 0
    for gym in Gym.objects.filter(is_active=True):
        with tenant_context.use_gym(gym):
            today = gym_today(gym)
            for series in Series.objects.filter(Q(ends_on__isnull=True) | Q(ends_on__gte=today)).select_related(
                "gym", "person", "class_type"
            ):
                with transaction.atomic():
                    created += len(_fill(series, first=today, skip_clashes=True))
    return created
