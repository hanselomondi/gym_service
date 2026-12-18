"""Encrypting secrets at rest, such as a gym's M-Pesa API keys.

Values are encrypted with Fernet (AES-128-CBC + HMAC) using `FIELD_ENCRYPTION_KEYS`. The
first key encrypts; every key decrypts, so a key can be rotated by putting the new one first
and re-saving the rows. Losing every key makes the values unreadable, so keep them with the
other production secrets.
"""

from __future__ import annotations

from functools import cache
from typing import Any

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import models


@cache
def _fernet() -> MultiFernet:
    keys = settings.FIELD_ENCRYPTION_KEYS
    if not keys:
        raise ImproperlyConfigured("Set FIELD_ENCRYPTION_KEYS to store encrypted fields.")
    return MultiFernet([Fernet(key) for key in keys])


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise ImproperlyConfigured("An encrypted field can't be read with FIELD_ENCRYPTION_KEYS.") from exc


class EncryptedTextField(models.TextField):
    """A text field stored encrypted. Empty strings are stored as they are.

    Can't be filtered or ordered on: the stored value changes every time it's saved.
    """

    def from_db_value(self, value: str | None, expression: Any, connection: Any) -> str | None:
        if not value:
            return value
        return decrypt(value)

    def get_prep_value(self, value: Any) -> Any:
        value = super().get_prep_value(value)
        if not value:
            return value
        return encrypt(value)
