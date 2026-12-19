"""Visit requests: taking them from the public site, answering them, and tidying up.

Every SMS to a visitor is a service message (it never counts against the gym's campaign
allowance) and goes out after the change commits (`send_message`).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import status

from apps.core.api.errors import ProblemError
from apps.messaging.models import Channel
from apps.messaging.services import send_message
from apps.tenancy.models import Gym, GymMembership

from .models import CLOSED_STATES, JOINABLE_STATES, OPEN_STATES, VisitRequest, VisitState

# Visitors pick a day from today up to this many days ahead.
BOOKING_WINDOW_DAYS = 14
# Someone onboarded with a visitor's phone number this long after their visit (or request)
# counts as having joined after that visit.
JOIN_WINDOW_DAYS = 60


# --- Errors -----------------------------------------------------------------------------


class VisitDayUnavailable(ProblemError):
    status_code = status.HTTP_400_BAD_REQUEST
    code = "visit-day-unavailable"
    title = "Pick another day"
    default_detail = f"Pick a day from today to {BOOKING_WINDOW_DAYS - 1} days ahead."


class VisitAlreadyBooked(ProblemError):
    status_code = status.HTTP_409_CONFLICT
    code = "visit-already-booked"
    title = "You already have a visit booked"
    default_detail = "This number already has a visit booked. We sent the time by SMS; call the gym to change it."


class TooManyVisitRequests(ProblemError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "too-many-visit-requests"
    title = "Too many requests today"
    default_detail = "This gym can't take more visit requests online today. Please call them instead."


class VisitTimeRequired(ProblemError):
    status_code = status.HTTP_400_BAD_REQUEST
    code = "visit-time-required"
    title = "Choose a time"
    default_detail = "Send `visit_at`, the time the visit is booked for."


class VisitNotJoinable(ProblemError):
    status_code = status.HTTP_409_CONFLICT
    code = "visit-not-joinable"
    title = "This visit request can't be linked"
    default_detail = "It was declined, or someone already joined from it. Onboard them from People instead."


class VisitTimeInPast(ProblemError):
    status_code = status.HTTP_400_BAD_REQUEST
    code = "visit-time-in-past"
    title = "That time has passed"
    default_detail = "Choose a time later than now."


# --- Dates ------------------------------------------------------------------------------


def gym_today(gym: Gym) -> date:
    return timezone.now().astimezone(ZoneInfo(gym.timezone)).date()


def bookable_days(gym: Gym) -> list[date]:
    """The days a visitor can ask for: today and the next BOOKING_WINDOW_DAYS - 1."""
    today = gym_today(gym)
    return [today + timedelta(days=n) for n in range(BOOKING_WINDOW_DAYS)]


def _day(value: date) -> str:
    return f"{value:%a} {value.day} {value:%b}"  # "Sat 27 Dec"


def _when(gym: Gym, moment: datetime) -> str:
    local = moment.astimezone(ZoneInfo(gym.timezone))
    return f"{_day(local.date())}, {local:%H:%M}"  # "Sat 27 Dec, 18:30"


# --- Taking requests --------------------------------------------------------------------


def request_visit(gym: Gym, *, name: str, phone_number: str, preferred_day: date, part_of_day: str) -> VisitRequest:
    """A request from the public site. Asking again before the gym answers updates the request."""
    if preferred_day not in bookable_days(gym):
        raise VisitDayUnavailable()

    with transaction.atomic():
        open_request = (
            VisitRequest.objects.select_for_update().filter(phone_number=phone_number, state__in=OPEN_STATES).first()
        )
        if open_request is not None:
            if open_request.state == VisitState.CONFIRMED:
                raise VisitAlreadyBooked()
            open_request.name = name
            open_request.preferred_day = preferred_day
            open_request.part_of_day = part_of_day
            open_request._change_reason = "Asked again from the public site"  # type: ignore[attr-defined]
            open_request.save()
            return open_request

        start_of_day = datetime.combine(gym_today(gym), datetime.min.time(), tzinfo=ZoneInfo(gym.timezone))
        if VisitRequest.objects.filter(created_at__gte=start_of_day).count() >= settings.VISIT_REQUESTS_PER_GYM_PER_DAY:
            raise TooManyVisitRequests()
        try:
            with transaction.atomic():
                return VisitRequest.objects.create(
                    gym=gym, name=name, phone_number=phone_number, preferred_day=preferred_day, part_of_day=part_of_day
                )
        except IntegrityError:  # the same number asked twice at the same moment
            raise VisitAlreadyBooked(
                "This number already has a visit request. We'll text you when the gym answers."
            ) from None


# --- Answering --------------------------------------------------------------------------


def confirm_visit(visit: VisitRequest, *, visit_at: datetime | None, by: Any, reason: str = "") -> VisitRequest:
    """Book (or move) the visit to `visit_at` and text the visitor the time."""
    if visit_at is None:
        raise VisitTimeRequired()
    if visit_at <= timezone.now():
        raise VisitTimeInPast()
    gym = visit.gym
    moved = visit.state == VisitState.CONFIRMED
    visit.visit_at = visit_at
    visit.confirm(by=by, reason=reason)
    visit.save()

    where = f" at {gym.address}" if gym.address else ""
    change = f" To change it, call {gym.phone}." if gym.phone else ""
    booked = "has moved to" if moved else "is booked for"
    body = f"{gym.name}: Hi {visit.first_name}, your visit {booked} {_when(gym, visit_at)}{where}.{change}"
    send_message(gym=gym, channel=Channel.SMS, to=visit.phone_number, body=body)
    return visit


def decline_visit(visit: VisitRequest, *, by: Any, reason: str = "") -> VisitRequest:
    """Turn the request down (or cancel a booked visit) and tell the visitor."""
    gym = visit.gym
    booked_for = visit.visit_at if visit.state == VisitState.CONFIRMED else None
    visit.decline(by=by, reason=reason)
    visit.save()

    if booked_for is not None:
        what = f"we have to cancel your visit on {_when(gym, booked_for)}"
    else:
        what = f"we can't book your visit on {_day(visit.preferred_day)}"
    other = f"call {gym.phone} or " if gym.phone else ""
    body = (
        f"{gym.name}: Hi {visit.first_name}, sorry, {what}. Please {other}pick another day at {gym.site_url('/#visit')}"
    )
    send_message(gym=gym, channel=Channel.SMS, to=visit.phone_number, body=body)
    return visit


# --- Joining ----------------------------------------------------------------------------


def joinable_visit(visit_id: Any) -> VisitRequest:
    """The current gym's request `visit_id`, if someone can still join from it."""
    visit = VisitRequest.objects.filter(pk=visit_id, state__in=JOINABLE_STATES).first()
    if visit is None:
        raise VisitNotJoinable()
    return visit


def record_join(
    membership: GymMembership, *, phone_number: str = "", visit: VisitRequest | None = None
) -> VisitRequest | None:
    """Mark the visit request a new member came from as joined, inside onboarding's transaction.

    `visit` is the request "Onboard as member" started from. Without one, the latest
    joinable request with the same phone number from the last JOIN_WINDOW_DAYS counts.
    """
    if visit is None:
        if not phone_number:
            return None
        since = timezone.now() - timedelta(days=JOIN_WINDOW_DAYS)
        visit = (
            VisitRequest.objects.filter(phone_number=phone_number, state__in=JOINABLE_STATES)
            .filter(Q(visit_at__gte=since) | Q(visit_at__isnull=True, created_at__gte=since))
            .order_by("-created_at")
            .first()
        )
        if visit is None:
            return None
    visit = VisitRequest.objects.select_for_update().get(pk=visit.pk)
    if visit.state not in JOINABLE_STATES:
        raise VisitNotJoinable()
    visit.membership = membership
    visit.join(reason="Onboarded as a member")
    visit.save()
    return visit


def expire_due(gym: Gym) -> int:
    """Close new requests whose day has passed without an answer. No SMS."""
    count = 0
    for visit in VisitRequest.all_tenants.filter(gym=gym, state=VisitState.NEW, preferred_day__lt=gym_today(gym)):
        with transaction.atomic():
            locked = VisitRequest.all_tenants.select_for_update().get(pk=visit.pk)
            if locked.state != VisitState.NEW:
                continue
            locked.expire(reason="The day passed without an answer")
            locked.save()
            count += 1
    return count


# --- Counts -----------------------------------------------------------------------------


@dataclass(frozen=True)
class VisitSummary:
    new: int
    confirmed: int
    visited: int
    closed: int
    waiting_over_a_day: int
    visited_last_30_days: int
    came_last_30_days: int
    joined_after_visit_last_30_days: int


def summary() -> VisitSummary:
    """Counts for the current gym's Visit requests page and dashboard."""
    now = timezone.now()
    month_ago = now - timedelta(days=30)
    counts = VisitRequest.objects.aggregate(
        new=Count("pk", filter=Q(state=VisitState.NEW)),
        confirmed=Count("pk", filter=Q(state=VisitState.CONFIRMED)),
        visited=Count("pk", filter=Q(state=VisitState.VISITED)),
        closed=Count("pk", filter=Q(state__in=CLOSED_STATES)),
        waiting_over_a_day=Count("pk", filter=Q(state=VisitState.NEW, created_at__lt=now - timedelta(days=1))),
        visited_last_30_days=Count("pk", filter=Q(state=VisitState.VISITED, visit_at__gte=month_ago)),
        came_last_30_days=Count(
            "pk",
            filter=Q(state__in=[VisitState.VISITED, VisitState.JOINED], visit_at__gte=month_ago, visit_at__lte=now),
        ),
        joined_after_visit_last_30_days=Count(
            "pk", filter=Q(state=VisitState.JOINED, visit_at__gte=month_ago, visit_at__lte=now)
        ),
    )
    return VisitSummary(**counts)
