"""Rate limits for the endpoints that answer without a token.

Every page of the web app calls the API from the Next.js server, so the API sees that
server's address, not the visitor's: rate limits by address would make every visitor
share one allowance. The web server passes the visitor's address in `X-Visitor-IP`.

A caller talking to the API directly can put anything in that header, so these limits
only slow scripts down. The real ceilings live in the services (for example a gym's daily
cap on visit requests).
"""

from __future__ import annotations

from rest_framework.request import Request
from rest_framework.throttling import ScopedRateThrottle

VISITOR_IP_HEADER = "X-Visitor-IP"


class VisitorRateThrottle(ScopedRateThrottle):
    """`ScopedRateThrottle` keyed by the visitor's address when the web server sends it."""

    def get_ident(self, request: Request) -> str:
        visitor = request.headers.get(VISITOR_IP_HEADER, "").strip()
        return visitor[:64] if visitor else super().get_ident(request)
