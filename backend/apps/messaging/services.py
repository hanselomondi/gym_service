"""Sending SMS and email: record first, deliver after the transaction commits.

Callers run inside their own transaction (e.g. creating a membership). If that
transaction rolls back, the message is never sent. If sending fails, the row is
marked `failed` with the reason and the error is logged (and reported to Sentry);
the caller's change stands, and the person can be sent the message again.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from apps.core import tenant_context

from .backends import get_sms_backend
from .models import Channel, OutboundMessage

if TYPE_CHECKING:
    from apps.tenancy.models import Gym

logger = logging.getLogger(__name__)


def send_message(
    *,
    gym: Gym,
    channel: str,
    to: str,
    body: str,
    subject: str = "",
    kind: str = OutboundMessage.Kind.SERVICE,
) -> OutboundMessage:
    message = OutboundMessage(gym=gym, channel=channel, recipient=to, subject=subject, body=body, kind=kind)
    message.save()
    transaction.on_commit(lambda: deliver(message.pk))
    return message


def deliver(message_id: object) -> None:
    with tenant_context.all_tenants():
        message = OutboundMessage.objects.get(pk=message_id)
        if message.state != OutboundMessage.State.QUEUED:
            return
        try:
            if message.channel == Channel.SMS:
                message.provider_message_id = get_sms_backend().send(message.recipient, message.body)
            else:
                send_mail(message.subject, message.body, None, [message.recipient])
        except Exception as exc:  # any provider failure: record it, never break the caller
            logger.exception("Sending %s %s to %s failed", message.channel, message.pk, message.recipient)
            message.error = str(exc)[:2000]
            message.mark_failed(reason="provider error")
        else:
            message.sent_at = timezone.now()
            message.mark_sent()
        message.save()
