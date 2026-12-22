"""What the gym tells people: each person's inbox, and the messages admins send.

A **Notification** is one item in one person's inbox: the record of everything they were
told, whether it also went by push or SMS. Automatic alerts carry a `dedupe_key`, so each
reaches a person once however often the job runs.

A **Campaign** is a message an admin sends to an audience, now or at a set time:

    scheduled --send--> sent
    scheduled --cancel--> cancelled

Sending turns it into a Notification per person, plus push and (when asked for and the
month's allowance covers it) SMS. See `services`.
"""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.db import models
from django_fsm import ConcurrentTransitionMixin, FSMField, transition
from simple_history.models import HistoricalRecords

from apps.core.fsm import requires_role
from apps.core.models import TenantScopedModel
from apps.tenancy.models import Role

_admin = requires_role(Role.ADMIN)


def _system_only(instance: Any, user: Any) -> bool:
    """For transitions only the sending job runs."""
    return False


class NotificationKind(models.TextChoices):
    CAMPAIGN = "campaign", "From the gym"
    EXPIRY_SOON = "expiry_soon", "Membership ending soon"
    EXPIRY_TOMORROW = "expiry_tomorrow", "Membership ends tomorrow"
    EXPIRY_TODAY = "expiry_today", "Membership ends today"
    EXPIRED = "expired", "Membership ended"
    GRADUATION = "graduation", "Plan change at renewal"
    CLASS_CHANGE = "class_change", "Class change"
    SHIFT_CHANGE = "shift_change", "Shift change"
    EVENT_CHANGE = "event_change", "Event change"
    EVENT_CANCELLED = "event_cancelled", "Event cancelled"


class Audience(models.TextChoices):
    EVERYONE = "everyone", "Everyone: members and staff"
    ACTIVE_MEMBERS = "active_members", "Members with an active plan"
    EXPIRED_MEMBERS = "expired_members", "Members whose plan has ended"
    PLAN_CATEGORY = "plan_category", "Members on a kind of plan"
    EXPIRING = "expiring", "Members whose plan ends soon"
    EVENT = "event", "People going to an event"
    STAFF = "staff", "Staff and instructors"


class CampaignState(models.TextChoices):
    SCHEDULED = "scheduled", "Scheduled"
    SENT = "sent", "Sent"
    CANCELLED = "cancelled", "Cancelled"


class Campaign(ConcurrentTransitionMixin, TenantScopedModel):
    title = models.CharField(max_length=80)
    body = models.TextField(max_length=640)
    audience = models.CharField(max_length=20, choices=Audience.choices)
    plan_category = models.CharField(max_length=20, blank=True, help_text="For `plan_category`.")
    within_days = models.PositiveSmallIntegerField(null=True, blank=True, help_text="For `expiring`.")
    event = models.ForeignKey("events.Event", null=True, blank=True, on_delete=models.PROTECT, related_name="campaigns")
    sms = models.BooleanField(default=False, help_text="Also by SMS, if the month's allowance covers it.")
    send_at = models.DateTimeField()
    state = FSMField(default=CampaignState.SCHEDULED, choices=CampaignState.choices, protected=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    sent_at = models.DateTimeField(null=True, blank=True)
    recipients = models.PositiveIntegerField(default=0)
    sms_sent = models.PositiveIntegerField(default=0, help_text="SMS messages queued.")
    sms_segments = models.PositiveIntegerField(default=0, help_text="SMS parts used from the allowance.")
    sms_note = models.CharField(max_length=200, blank=True, help_text="Why SMS wasn't used, if it was asked for.")

    history = HistoricalRecords()

    class Meta:
        ordering = ["-send_at"]
        constraints = [
            models.CheckConstraint(condition=models.Q(state__in=CampaignState.values), name="campaign_state_valid"),
            models.CheckConstraint(condition=models.Q(audience__in=Audience.values), name="campaign_audience_valid"),
        ]
        indexes = [models.Index(fields=["gym", "state", "send_at"])]

    def __str__(self) -> str:
        return f"{self.title} ({self.state})"

    @transition(field=state, source=CampaignState.SCHEDULED, target=CampaignState.SENT, permission=_system_only)
    def send(self, *, by: Any = None, reason: str = "") -> None:
        pass

    @transition(field=state, source=CampaignState.SCHEDULED, target=CampaignState.CANCELLED, permission=_admin)
    def cancel(self, *, by: Any = None, reason: str = "") -> None:
        pass


class Notification(TenantScopedModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    kind = models.CharField(max_length=20, choices=NotificationKind.choices)
    title = models.CharField(max_length=120)
    body = models.TextField()
    link = models.CharField(max_length=200, blank=True, help_text="Where tapping it goes, e.g. /me/events.")
    campaign = models.ForeignKey(
        Campaign, null=True, blank=True, on_delete=models.CASCADE, related_name="notifications"
    )
    dedupe_key = models.CharField(max_length=120, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["gym", "user", "dedupe_key"],
                condition=~models.Q(dedupe_key=""),
                name="notification_once_per_key",
            ),
        ]
        indexes = [models.Index(fields=["gym", "user", "created_at"])]

    def __str__(self) -> str:
        return f"{self.title} for {self.user_id}"
