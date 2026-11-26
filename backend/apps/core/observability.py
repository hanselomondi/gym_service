"""Sentry event scrubbing. Phone numbers, M-Pesa data and tokens never leave the API."""

import re
from typing import Any

_PHONE = re.compile(r"(?:\+?254|0)[17]\d{8}")
_SENSITIVE_KEYS = {"authorization", "phone", "phone_number", "msisdn", "passkey", "password", "token", "receipt"}


def _scrub(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: "[scrubbed]" if k.lower() in _SENSITIVE_KEYS else _scrub(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_scrub(v) for v in value]
    if isinstance(value, str):
        return _PHONE.sub("[phone]", value)
    return value


def scrub_event(event: Any, hint: Any) -> Any:
    return _scrub(event)
