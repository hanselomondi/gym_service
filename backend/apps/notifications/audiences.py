"""Who a campaign goes to. Each audience turns into the people in it, as their memberships.

Only people whose membership is active are reached: invited people haven't signed in yet
and deactivated ones have left. Family dependants have no account, so the holder gets the
family's messages. Adding an audience is a new function here and a new `Audience` value.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING

from django.db.models import QuerySet

from apps.events.models import LIVE_REGISTRATION_STATES, EventRegistration
from apps.subscriptions.models import Subscription, SubscriptionState
from apps.subscriptions.services import gym_today
from apps.tenancy.models import GymMembership, Role

from .models import Audience

if TYPE_CHECKING:
    from apps.events.models import Event
    from apps.tenancy.models import Gym


@dataclass(frozen=True)
class Target:
    """An audience and the details it needs."""

    audience: str
    plan_category: str = ""
    within_days: int | None = None
    event: Event | None = None


def _people(gym: Gym) -> QuerySet[GymMembership]:
    return GymMembership.objects.filter(gym=gym, state=GymMembership.State.ACTIVE).select_related("user")


def _holders(gym: Gym, subscriptions: QuerySet[Subscription]) -> QuerySet[GymMembership]:
    return _people(gym).filter(role=Role.CLIENT, user__in=subscriptions.values("holder"))


def _everyone(gym: Gym, target: Target) -> QuerySet[GymMembership]:
    return _people(gym).exclude(role=Role.ADMIN)


def _active(gym: Gym, target: Target) -> QuerySet[GymMembership]:
    return _holders(gym, Subscription.objects.filter(gym=gym, state=SubscriptionState.ACTIVE))


def _expired(gym: Gym, target: Target) -> QuerySet[GymMembership]:
    return _holders(gym, Subscription.objects.filter(gym=gym, state=SubscriptionState.EXPIRED))


def _plan_category(gym: Gym, target: Target) -> QuerySet[GymMembership]:
    subs = Subscription.objects.filter(gym=gym, state=SubscriptionState.ACTIVE, plan__category=target.plan_category)
    return _holders(gym, subs)


def _expiring(gym: Gym, target: Target) -> QuerySet[GymMembership]:
    today = gym_today(gym)
    last = today + timedelta(days=(target.within_days or 7) - 1)
    subs = Subscription.objects.filter(gym=gym, state=SubscriptionState.ACTIVE, ends_on__gte=today, ends_on__lte=last)
    return _holders(gym, subs)


def _event(gym: Gym, target: Target) -> QuerySet[GymMembership]:
    going = EventRegistration.objects.filter(event=target.event, state__in=LIVE_REGISTRATION_STATES)
    return _people(gym).filter(pk__in=going.values("member"))


def _staff(gym: Gym, target: Target) -> QuerySet[GymMembership]:
    return _people(gym).filter(role__in=[Role.INSTRUCTOR, Role.STAFF])


AUDIENCES: dict[str, Callable[[Gym, Target], QuerySet[GymMembership]]] = {
    Audience.EVERYONE: _everyone,
    Audience.ACTIVE_MEMBERS: _active,
    Audience.EXPIRED_MEMBERS: _expired,
    Audience.PLAN_CATEGORY: _plan_category,
    Audience.EXPIRING: _expiring,
    Audience.EVENT: _event,
    Audience.STAFF: _staff,
}


def resolve(gym: Gym, target: Target) -> QuerySet[GymMembership]:
    return AUDIENCES[target.audience](gym, target).order_by("pk")
