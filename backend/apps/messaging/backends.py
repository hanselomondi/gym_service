"""SMS senders, chosen by the `SMS_BACKEND` setting. Email uses Django's own backends."""

from __future__ import annotations

import logging
import uuid
from typing import Protocol

import httpx
from django.conf import settings

logger = logging.getLogger(__name__)


class SmsError(Exception):
    pass


class SmsBackend(Protocol):
    def send(self, to: str, body: str) -> str:
        """Send one SMS and return the provider's message id."""
        ...


class LogSmsBackend:
    """Writes the SMS to the log instead of sending it. For local development and tests."""

    def send(self, to: str, body: str) -> str:
        logger.info("SMS to %s: %s", to, body)
        return f"log-{uuid.uuid4()}"


class AfricasTalkingSmsBackend:
    """Africa's Talking bulk SMS API. With username "sandbox", messages only reach the
    sandbox simulator, never real phones."""

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self.username = settings.AFRICASTALKING_USERNAME
        host = "api.sandbox.africastalking.com" if self.username == "sandbox" else "api.africastalking.com"
        self._http = httpx.Client(base_url=f"https://{host}", timeout=15, transport=transport)

    def send(self, to: str, body: str) -> str:
        data = {"username": self.username, "to": to, "message": body}
        if settings.AFRICASTALKING_SENDER_ID:
            data["from"] = settings.AFRICASTALKING_SENDER_ID
        try:
            res = self._http.post(
                "/version1/messaging",
                data=data,
                headers={"apiKey": settings.AFRICASTALKING_API_KEY, "Accept": "application/json"},
            )
        except httpx.HTTPError as exc:
            raise SmsError(f"Africa's Talking is unreachable: {exc}") from exc
        if res.status_code >= 300:
            raise SmsError(f"Africa's Talking returned HTTP {res.status_code}: {res.text[:200]}")
        recipients = res.json().get("SMSMessageData", {}).get("Recipients", [])
        if not recipients or recipients[0].get("status") != "Success":
            status = recipients[0].get("status") if recipients else "no recipients"
            raise SmsError(f"Africa's Talking did not accept the message: {status}")
        return str(recipients[0].get("messageId", ""))


BACKENDS: dict[str, type[SmsBackend]] = {
    "log": LogSmsBackend,
    "africastalking": AfricasTalkingSmsBackend,
}


def get_sms_backend() -> SmsBackend:
    try:
        return BACKENDS[settings.SMS_BACKEND]()
    except KeyError as exc:
        raise SmsError(f"Unknown SMS_BACKEND {settings.SMS_BACKEND!r}; use one of {sorted(BACKENDS)}") from exc
