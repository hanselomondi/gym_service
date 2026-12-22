"""Every SMS and email the platform sends, one row each.

The row is written in the same transaction as the change that caused it, and the
message goes out after that transaction commits (see `services.send_message`). Rows
are also the record for the gym's SMS allowance later: `kind=campaign` counts against
the 400 included campaign SMS a month, `kind=service` (activation links, confirmations)
never does. Push messages are addressed to a user (their id), and go to each browser or
phone they turned notifications on in (`PushSubscription`).
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django_fsm import FSMField, transition

from apps.core.models import TenantScopedModel


class ContactChannel(models.TextChoices):
    """Ways to reach someone at an address they gave: what a set-password link can use."""

    SMS = "sms", "SMS"
    EMAIL = "email", "Email"


class Channel(models.TextChoices):
    SMS = "sms", "SMS"
    EMAIL = "email", "Email"
    PUSH = "push", "Push"


class OutboundMessage(TenantScopedModel):
    """State machine: queued --mark_sent--> sent, queued --mark_failed--> failed."""

    class Kind(models.TextChoices):
        SERVICE = "service", "Service"
        CAMPAIGN = "campaign", "Campaign"

    class State(models.TextChoices):
        QUEUED = "queued", "Queued"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"

    channel = models.CharField(max_length=10, choices=Channel.choices)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.SERVICE)
    recipient = models.CharField(max_length=254, help_text="E.164 phone number, email address, or user id for push")
    subject = models.CharField(max_length=200, blank=True)
    body = models.TextField(help_text="For push, JSON with the title, body and link.")
    segments = models.PositiveSmallIntegerField(default=0, help_text="SMS parts this message is billed as.")
    state = FSMField(default=State.QUEUED, choices=State.choices, protected=True)
    provider_message_id = models.CharField(max_length=128, blank=True)
    error = models.TextField(blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["gym", "channel", "kind", "created_at"])]

    def __str__(self) -> str:
        return f"{self.channel} to {self.recipient} ({self.state})"

    @transition(field=state, source=State.QUEUED, target=State.SENT)
    def mark_sent(self, *, by: object = None, reason: str = "") -> None:
        pass

    @transition(field=state, source=State.QUEUED, target=State.FAILED)
    def mark_failed(self, *, by: object = None, reason: str = "") -> None:
        pass


class PushSubscription(TenantScopedModel):
    """A browser or phone that agreed to show this person's notifications from this gym."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="push_subscriptions")
    endpoint = models.URLField(max_length=1000)
    p256dh = models.CharField(max_length=200)
    auth = models.CharField(max_length=100)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["gym", "endpoint"], name="uniq_push_endpoint_per_gym")]

    def __str__(self) -> str:
        return f"push for {self.user_id}"
