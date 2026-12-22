"""Telling people things: into their inbox, by push, and sometimes by SMS.

`notify` is the one way in. It writes an inbox item per person, and queues a push for
everyone with notifications turned on, plus SMS when asked. Delivery happens after the
transaction commits (see `apps.messaging.services`).

Campaigns are what admins write. SMS for them comes from a monthly allowance per gym
(`CAMPAIGN_SMS_PER_MONTH` parts). A campaign uses SMS only when the whole audience fits in
what's left; otherwise it goes by inbox and push, and `sms_note` says why.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from apps.core import tenant_context
from apps.core.api.errors import ProblemError
from apps.messaging.models import Channel, OutboundMessage, PushSubscription
from apps.messaging.push import push_enabled
from apps.messaging.services import push_message, queue_many
from apps.messaging.sms import segments
from apps.subscriptions.services import gym_today
from apps.tenancy.models import Gym, GymMembership

from . import audiences
from .audiences import Target
from .models import Audience, Campaign, CampaignState, Notification, NotificationKind

INBOX = "/inbox"


class SendTimePassed(ProblemError):
    status_code = 400
    code = "send-time-passed"
    title = "That time has passed"
    default_detail = "Choose a time from now on, or send it now."


# --- Telling people ----------------------------------------------------------------------


def notify(
    *,
    gym: Gym,
    users: Iterable[Any],
    kind: str,
    title: str,
    body: str,
    link: str = "",
    dedupe_key: str = "",
    campaign: Campaign | None = None,
    sms_body: str = "",
    sms_to: Iterable[Any] = (),
    message_kind: str = OutboundMessage.Kind.SERVICE,
) -> list[Notification]:
    """Put a notification in each person's inbox and push it to their devices.

    With `dedupe_key`, someone who already has a notification with that key is skipped, so
    a job can run as often as it likes. `sms_to` (a subset of `users`) also get `sms_body`.
    """
    people = {u.pk: u for u in users}
    if dedupe_key and people:
        already = Notification.objects.filter(gym=gym, user__in=people, dedupe_key=dedupe_key)
        for user_id in already.values_list("user_id", flat=True):
            people.pop(user_id, None)
    if not people:
        return []

    items = [
        Notification(
            gym=gym,
            user=user,
            kind=kind,
            title=title,
            body=body,
            link=link,
            campaign=campaign,
            dedupe_key=dedupe_key,
        )
        for user in people.values()
    ]
    if dedupe_key:
        created = []
        for item in items:
            try:
                with transaction.atomic():
                    item.save()
            except IntegrityError:  # another run got there first
                continue
            created.append(item)
        items = created
    else:
        Notification.objects.bulk_create(items)

    reached = {item.user_id for item in items}
    messages: list[OutboundMessage] = []
    if push_enabled():
        with_devices = set(PushSubscription.objects.filter(gym=gym, user__in=reached).values_list("user_id", flat=True))
        messages += [
            push_message(gym=gym, user=people[uid], title=title, body=body, url=link or INBOX, kind=message_kind)
            for uid in with_devices
        ]
    if sms_body:
        messages += [
            OutboundMessage(gym=gym, channel=Channel.SMS, recipient=user.phone_number, body=sms_body, kind=message_kind)
            for user in sms_to
            if user.pk in reached and user.phone_number
        ]
    queue_many(messages)
    return items


# --- SMS allowance -------------------------------------------------------------------------


@dataclass(frozen=True)
class Allowance:
    month: date
    allowance: int
    used: int

    @property
    def left(self) -> int:
        return max(self.allowance - self.used, 0)


def sms_allowance(gym: Gym) -> Allowance:
    """Campaign SMS parts used this month (gym time), out of the month's allowance."""
    month = gym_today(gym).replace(day=1)
    start = datetime(month.year, month.month, 1, tzinfo=ZoneInfo(gym.timezone))
    used = (
        OutboundMessage.objects.filter(
            gym=gym, channel=Channel.SMS, kind=OutboundMessage.Kind.CAMPAIGN, created_at__gte=start
        )
        .exclude(state=OutboundMessage.State.FAILED)
        .aggregate(total=Sum("segments"))["total"]
    )
    return Allowance(month=month, allowance=settings.CAMPAIGN_SMS_PER_MONTH, used=used or 0)


def campaign_sms_text(gym: Gym, body: str) -> str:
    return f"{gym.name}: {body}"


# --- Campaigns -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Reach:
    """Who a campaign would reach now, and what it would cost in SMS."""

    people: int
    by_sms: int
    sms_parts_each: int
    allowance: Allowance

    @property
    def sms_parts(self) -> int:
        return self.by_sms * self.sms_parts_each

    @property
    def sms_fits(self) -> bool:
        return self.sms_parts <= self.allowance.left


def _sms_people(people: Sequence[GymMembership]) -> list[GymMembership]:
    return [m for m in people if m.campaign_sms and m.user.phone_number]


def reach(gym: Gym, target: Target, body: str) -> Reach:
    people = list(audiences.resolve(gym, target))
    return Reach(
        people=len(people),
        by_sms=len(_sms_people(people)),
        sms_parts_each=segments(campaign_sms_text(gym, body)) if body else 0,
        allowance=sms_allowance(gym),
    )


def target_of(campaign: Campaign) -> Target:
    return Target(
        audience=campaign.audience,
        plan_category=campaign.plan_category,
        within_days=campaign.within_days,
        event=campaign.event,
    )


@transaction.atomic
def create_campaign(gym: Gym, *, by: Any, send_at: datetime | None = None, **fields: Any) -> Campaign:
    """Schedule a campaign, or send it straight away when `send_at` is empty or now."""
    now = timezone.now()
    if send_at is not None and send_at < now - timedelta(minutes=1):
        raise SendTimePassed()
    campaign = Campaign.objects.create(gym=gym, created_by=by, send_at=send_at or now, **fields)
    if campaign.send_at <= now:
        send_campaign(campaign)
        campaign.refresh_from_db()
    return campaign


def send_campaign(campaign: Campaign) -> bool:
    """Send a scheduled campaign: inbox, push and, if it fits the allowance, SMS. False if
    it was already sent or cancelled."""
    with transaction.atomic():
        Gym.objects.select_for_update().get(pk=campaign.gym_id)  # one allowance check at a time
        campaign = Campaign.objects.select_for_update().get(pk=campaign.pk)
        if campaign.state != CampaignState.SCHEDULED:
            return False
        gym = campaign.gym
        people = list(audiences.resolve(gym, target_of(campaign)))
        sms_text = campaign_sms_text(gym, campaign.body)
        sms_people: list[GymMembership] = []
        if campaign.sms:
            wanted = _sms_people(people)
            needed = len(wanted) * segments(sms_text)
            left = sms_allowance(gym).left
            if not wanted:
                campaign.sms_note = "Nobody in this audience gets gym news by SMS."
            elif needed > left:
                campaign.sms_note = f"Not enough SMS left this month: needed {needed}, {left} left."
            else:
                sms_people = wanted
                campaign.sms_sent = len(wanted)
                campaign.sms_segments = needed
        notify(
            gym=gym,
            users=[m.user for m in people],
            kind=NotificationKind.CAMPAIGN,
            title=campaign.title,
            body=campaign.body,
            link="/me/events" if campaign.audience == Audience.EVENT else "",
            campaign=campaign,
            sms_body=sms_text,
            sms_to=[m.user for m in sms_people],
            message_kind=OutboundMessage.Kind.CAMPAIGN,
        )
        campaign.recipients = len(people)
        campaign.sent_at = timezone.now()
        campaign.send()
        campaign.save()
        return True


def send_due_campaigns(now: datetime | None = None) -> int:
    """Send every scheduled campaign whose time has come. For `run_scheduled_jobs`."""
    now = now or timezone.now()
    sent = 0
    for gym in Gym.objects.filter(is_active=True):
        with tenant_context.use_gym(gym):
            for campaign in Campaign.objects.filter(state=CampaignState.SCHEDULED, send_at__lte=now):
                sent += send_campaign(campaign)
    return sent


# --- Inbox ---------------------------------------------------------------------------------


def mark_read(items: Iterable[Notification]) -> int:
    ids = [n.pk for n in items if n.read_at is None]
    return Notification.objects.filter(pk__in=ids).update(read_at=timezone.now())
