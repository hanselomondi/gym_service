"""How many SMS parts a text is billed as.

Plain text uses the GSM 03.38 alphabet: 160 characters in one SMS, or 153 per part when
split. A character outside it (an emoji, a curly quote) makes the whole text Unicode:
70 characters, or 67 per part. A few GSM characters, such as € and [, take two places.
"""

from __future__ import annotations

import math

GSM_BASIC = set(
    "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?"
    "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà"
)
GSM_EXTENDED = set("^{}\\[~]|€\f")


def segments(text: str) -> int:
    """SMS parts needed for `text`; 0 for an empty text."""
    if not text:
        return 0
    if all(c in GSM_BASIC or c in GSM_EXTENDED for c in text):
        length = len(text) + sum(1 for c in text if c in GSM_EXTENDED)
        single, part = 160, 153
    else:
        length = len(text.encode("utf-16-le")) // 2
        single, part = 70, 67
    return 1 if length <= single else math.ceil(length / part)
