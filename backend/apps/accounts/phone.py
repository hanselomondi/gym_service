"""Phone numbers: one stored form (E.164) and one sign-in form (digits only).

Admins type numbers the way Kenyans write them ("0712 345 678", "+254 712 345678",
"254712345678"). We store E.164 ("+254712345678") and use the digits alone
("254712345678") as the Keycloak username for people without an email, because
that is the form the SMS and the activation page tell them to type.
"""

from __future__ import annotations

import re

KENYA = "254"


class InvalidPhoneNumber(ValueError):
    pass


def normalise_phone(raw: str) -> str:
    """Return the E.164 form of a phone number, or raise `InvalidPhoneNumber`.

    Local Kenyan numbers (07…, 01…) get the 254 country code; other countries must be
    written with their code (+44…).
    """
    digits = re.sub(r"[\s\-().]", "", raw or "")
    if digits.startswith("+"):
        digits = digits[1:]
    elif digits.startswith("00"):
        digits = digits[2:]
    elif digits.startswith("0") and len(digits) == 10:
        digits = KENYA + digits[1:]
    elif len(digits) == 9 and digits[0] in "17":
        digits = KENYA + digits

    if not digits.isdigit():
        raise InvalidPhoneNumber("Use digits only, e.g. 0712 345 678.")
    if digits.startswith(KENYA):
        if len(digits) != 12 or digits[3] not in "17":
            raise InvalidPhoneNumber("Kenyan numbers have 9 digits after 254 and start with 7 or 1.")
    elif not 8 <= len(digits) <= 15:
        raise InvalidPhoneNumber("Enter a full number, with the country code for numbers outside Kenya.")
    return f"+{digits}"


def phone_username(e164: str) -> str:
    """The sign-in username for someone with only a phone: the E.164 number without '+'."""
    return e164.lstrip("+")
