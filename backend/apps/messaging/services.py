"""Sending SMS, email and push: record first, deliver after the transaction commits.

Callers run inside their own transaction (e.g. creating a membership). If that
transaction rolls back, the message is never sent. If sending fails, the row is
marked `failed` with the reason and the error is logged (and reported to Sentry);
the caller's change stands, and the person can be sent the message again.

Many messages at once (a campaign) are delivered by a background thread after the commit,
so the request doesn't wait for hundreds of SMS. Anything still queued a few minutes later
(the process stopped, say) is delivered by the `deliver_queued` job. Each delivery locks its
row, so a message is never sent twice.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Iterable, Sequence
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from django.conf import settings
from django.core.mail import send_mail
from django.db import close_old_connections, transaction
from django.utils import timezone

from apps.core import tenant_context

from .backends import get_sms_backend
from .models import Channel, OutboundMessage, PushSubscription
from .push import send_push
from .sms import segments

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
    message = OutboundMessage(
        gym=gym,
        channel=channel,
        recipient=to,
        subject=subject,
        body=body,
        kind=kind,
        segments=segments(body) if channel == Channel.SMS else 0,
    )
    message.save()
    transaction.on_commit(lambda: deliver(message.pk))
    return message


def push_message(*, gym: Gym, user: Any, title: str, body: str, url: str, kind: str) -> OutboundMessage:
    """An unsaved push message for `user`; see `queue_many`."""
    payload = json.dumps({"title": title, "body": body, "url": url})
    return OutboundMessage(
        gym=gym,
        channel=Channel.PUSH,
        recipient=str(user.pk),
        body=payload,
        kind=kind,
    )


def queue_many(messages: list[OutboundMessage]) -> None:
    """Save `messages` and deliver them in the background once the transaction commits."""
    for message in messages:
        if message.channel == Channel.SMS:
            message.segments = segments(message.body)
    OutboundMessage.all_tenants.bulk_create(messages)
    ids = [m.pk for m in messages]
    if ids:
        transaction.on_commit(lambda: _deliver_in_background(ids))


def _deliver_in_background(ids: Sequence[object]) -> None:
    if not settings.DELIVER_IN_BACKGROUND:
        _deliver_all(ids)
        return
    threading.Thread(target=_deliver_all, args=(ids,), daemon=True).start()


def _deliver_all(ids: Iterable[object]) -> None:
    try:
        for pk in ids:
            deliver(pk)
    finally:
        if settings.DELIVER_IN_BACKGROUND:
            close_old_connections()


def deliver_queued(older_than: timedelta = timedelta(minutes=2)) -> int:
    """Deliver messages still queued after `older_than`. For `run_scheduled_jobs`."""
    with tenant_context.all_tenants():
        due = list(
            OutboundMessage.objects.filter(
                state=OutboundMessage.State.QUEUED, created_at__lte=timezone.now() - older_than
            ).values_list("pk", flat=True)[:1000]
        )
    for pk in due:
        deliver(pk)
    return len(due)


def _push(message: OutboundMessage) -> str:
    devices = list(PushSubscription.all_tenants.filter(gym_id=message.gym_id, user_id=message.recipient))
    shown = sum(send_push(device, json.loads(message.body)) for device in devices)
    if not shown:
        raise RuntimeError("No device took the notification; notifications may be off.")
    return f"{shown} device{'s' if shown != 1 else ''}"


def deliver(message_id: object) -> None:
    with tenant_context.all_tenants(), transaction.atomic():
        message = OutboundMessage.objects.select_for_update(skip_locked=True).filter(pk=message_id).first()
        if message is None or message.state != OutboundMessage.State.QUEUED:
            return
        try:
            if message.channel == Channel.SMS:
                message.provider_message_id = get_sms_backend().send(message.recipient, message.body)
            elif message.channel == Channel.PUSH:
                message.provider_message_id = _push(message)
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
