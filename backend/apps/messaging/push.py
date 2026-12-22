"""Web Push (VAPID). Off unless `VAPID_PUBLIC_KEY` and `VAPID_PRIVATE_KEY` are set."""

from __future__ import annotations

import json
from typing import Any

from django.conf import settings
from pywebpush import WebPushException, webpush

from .models import PushSubscription


class PushError(Exception):
    pass


def push_enabled() -> bool:
    return bool(settings.VAPID_PUBLIC_KEY and settings.VAPID_PRIVATE_KEY)


def send_push(subscription: PushSubscription, payload: dict[str, Any]) -> bool:
    """Show `payload` on one device. False, and the subscription deleted, when the browser
    says it no longer exists (the person turned notifications off or cleared site data)."""
    try:
        webpush(
            subscription_info={
                "endpoint": subscription.endpoint,
                "keys": {"p256dh": subscription.p256dh, "auth": subscription.auth},
            },
            data=json.dumps(payload),
            vapid_private_key=settings.VAPID_PRIVATE_KEY,
            vapid_claims={"sub": settings.VAPID_SUBJECT},
            ttl=24 * 3600,
            timeout=10,
        )
    except WebPushException as exc:
        status = getattr(exc.response, "status_code", None)
        if status in (404, 410):
            subscription.delete()
            return False
        raise PushError(f"Push service returned {status}: {exc}") from exc
    return True
