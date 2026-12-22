"""Automatic reminders about a member's own membership.

| When | Says | How |
| --- | --- | --- |
| 2–7 days before the last day | It ends in N days | inbox, push |
| The day before | It ends tomorrow | inbox, push, SMS |
| The last day | It ends today | inbox, push |
| 1–3 days after | It has ended | inbox, push |
| Next renewal within 14 days, on a student plan they no longer qualify for | They move plan | inbox, push |

Each goes to a person once per membership end date (renewing moves the date, so the next
round starts afresh). Alerts go out between 08:00 and 20:00 gym time, never at night.
"""

from __future__ import annotations

from datetime import date, datetime, time
from typing import cast
from zoneinfo import ZoneInfo

from django.utils import timezone

from apps.core import tenant_context
from apps.subscriptions.models import Subscription, SubscriptionState
from apps.subscriptions.services import next_period_start, resolve_renewal_plan
from apps.tenancy.models import Gym, GymMembership, Role

from .models import NotificationKind
from .services import notify

QUIET_BEFORE = time(8)
QUIET_FROM = time(20)
GRADUATION_NOTICE_DAYS = 14


def _day(day: date) -> str:
    return f"{day:%a %-d %b}"


def send_alerts(gym: Gym, now: datetime | None = None) -> int:
    """Send the alerts due today in `gym`. Returns how many people were told something."""
    local = (now or timezone.now()).astimezone(ZoneInfo(gym.timezone))
    if not QUIET_BEFORE <= local.time() < QUIET_FROM:
        return 0
    today = local.date()
    told = 0
    with tenant_context.use_gym(gym):
        members = set(
            GymMembership.objects.filter(gym=gym, role=Role.CLIENT, state=GymMembership.State.ACTIVE).values_list(
                "user_id", flat=True
            )
        )
        subs = Subscription.objects.filter(
            state__in=[SubscriptionState.ACTIVE, SubscriptionState.EXPIRED], ends_on__isnull=False
        ).select_related("holder", "plan", "gym")
        for sub in subs:
            if sub.holder_id in members:
                told += _expiry(sub, today) + _graduation(sub, today)
    return told


def _expiry(sub: Subscription, today: date) -> int:
    ends = cast("date", sub.ends_on)
    days = (ends - today).days
    renew = sub.gym.site_url("/me")
    if sub.state == SubscriptionState.EXPIRED:
        if not 1 <= -days <= 3:
            return 0
        kind, title = NotificationKind.EXPIRED, "Your membership has ended"
        body = f"It ended on {_day(ends)}, so the door won't open for you. Renew to come back."
    elif days == 0:
        kind, title = NotificationKind.EXPIRY_TODAY, "Your membership ends today"
        body = "Today is your last day. Renew now and you keep every day you've paid for."
    elif days == 1:
        kind, title = NotificationKind.EXPIRY_TOMORROW, "Your membership ends tomorrow"
        body = f"Your last day is {_day(ends)}. Renew to keep the door open."
    elif 2 <= days <= 7:
        kind, title = NotificationKind.EXPIRY_SOON, f"Your membership ends in {days} days"
        body = f"Your last day is {_day(ends)}. Renew early and you keep every day you've paid for."
    else:
        return 0
    sms = ""
    if kind == NotificationKind.EXPIRY_TOMORROW:
        sms = f"{sub.gym.name}: your membership ends tomorrow, {_day(ends)}. Renew in the app: {renew}"
    return len(
        notify(
            gym=sub.gym,
            users=[sub.holder],
            kind=kind,
            title=title,
            body=body,
            link="/me",
            dedupe_key=f"{kind}:{sub.pk}:{ends}",
            sms_body=sms,
            sms_to=[sub.holder],
        )
    )


def _graduation(sub: Subscription, today: date) -> int:
    if sub.state != SubscriptionState.ACTIVE:
        return 0
    start = next_period_start(sub, today)
    if (start - today).days > GRADUATION_NOTICE_DAYS:
        return 0
    renewal = resolve_renewal_plan(sub, start)
    if renewal.reason != "graduated":
        return 0
    plan = renewal.plan
    return len(
        notify(
            gym=sub.gym,
            users=[sub.holder],
            kind=NotificationKind.GRADUATION,
            title=f"From {_day(start)} you'll be on {plan.name}",
            body=(
                f"Your student pricing ends, so your next renewal is {plan.name} at KES {plan.price_kes:,}. "
                "Got a new student ID? Show it at the front desk before then."
            ),
            link="/me",
            dedupe_key=f"graduation:{sub.pk}:{start}",
        )
    )


def send_all_alerts(now: datetime | None = None) -> int:
    """For `run_scheduled_jobs`."""
    return sum(send_alerts(gym, now) for gym in Gym.objects.filter(is_active=True))
