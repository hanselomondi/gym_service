"""Every SMS and email the platform sends, one row each.

The row is written in the same transaction as the change that caused it, and the
message goes out after that transaction commits (see `services.send_message`). Rows
are also the record for the gym's SMS allowance later: `kind=campaign` counts against
the 400 included campaign SMS a month, `kind=service` (activation links, confirmations)
never does.
"""

from __future__ import annotations

from django.db import models
from django_fsm import FSMField, transition

from apps.core.models import TenantScopedModel


class Channel(models.TextChoices):
    SMS = "sms", "SMS"
    EMAIL = "email", "Email"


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
    recipient = models.CharField(max_length=254, help_text="E.164 phone number or email address")
    subject = models.CharField(max_length=200, blank=True)
    body = models.TextField()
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
