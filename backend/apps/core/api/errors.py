"""RFC 9457 problem-details errors for every API response.

Every error has a stable `type` URI that third-party clients can switch on,
plus `title`, `status`, `detail` and `instance`. Validation errors add
`errors` with the field-level messages.
"""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler

PROBLEM_CONTENT_TYPE = "application/problem+json"


class ProblemError(exceptions.APIException):
    """Base for domain errors with their own problem type."""

    code: str = "error"
    title: str = "Error"

    def __init__(self, detail: str | None = None, **extra: Any) -> None:
        super().__init__(detail or self.default_detail)
        self.extra = extra


class InvalidTransition(ProblemError):
    status_code = status.HTTP_409_CONFLICT
    code = "invalid-transition"
    title = "Transition not allowed"
    default_detail = "This change is not allowed from the object's current state."


class TenantNotFound(ProblemError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "gym-not-found"
    title = "Gym not found"
    default_detail = "No gym matches the X-Gym header or the request host."


class TenantRequired(ProblemError):
    status_code = status.HTTP_400_BAD_REQUEST
    code = "gym-required"
    title = "Gym required"
    default_detail = "This endpoint acts on one gym. Send the gym's slug in the X-Gym header."


_GENERIC = {
    exceptions.ValidationError: ("validation-error", "Your request has invalid fields"),
    exceptions.ParseError: ("malformed-request", "Malformed request"),
    exceptions.NotAuthenticated: ("not-authenticated", "Authentication required"),
    exceptions.AuthenticationFailed: ("authentication-failed", "Authentication failed"),
    exceptions.PermissionDenied: ("forbidden", "Not allowed"),
    exceptions.NotFound: ("not-found", "Not found"),
    exceptions.MethodNotAllowed: ("method-not-allowed", "Method not allowed"),
    exceptions.NotAcceptable: ("not-acceptable", "Not acceptable"),
    exceptions.UnsupportedMediaType: ("unsupported-media-type", "Unsupported media type"),
    exceptions.Throttled: ("rate-limited", "Too many requests"),
}


def _type_uri(code: str) -> str:
    return f"{settings.ERROR_DOCS_BASE_URL}{code}"


def _classify(exc: Exception) -> tuple[str, str]:
    if isinstance(exc, ProblemError):
        return exc.code, exc.title
    for cls, value in _GENERIC.items():
        if isinstance(exc, cls):
            return value
    return "error", "Error"


def problem_details_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    if isinstance(exc, Http404):
        exc = exceptions.NotFound()
    elif isinstance(exc, DjangoPermissionDenied):
        exc = exceptions.PermissionDenied()

    response = exception_handler(exc, context)
    if response is None:
        return None  # unexpected error: let Django return a 500 and Sentry capture it

    code, title = _classify(exc)
    request = context.get("request")
    body: dict[str, Any] = {
        "type": _type_uri(code),
        "title": title,
        "status": response.status_code,
        "instance": request.get_full_path() if request is not None else None,
    }
    if isinstance(exc, exceptions.ValidationError):
        body["detail"] = "Fix the fields listed in `errors` and try again."
        body["errors"] = response.data
    else:
        detail = response.data.get("detail") if isinstance(response.data, dict) else response.data
        body["detail"] = str(detail)
    if isinstance(exc, ProblemError):
        body.update(exc.extra)

    response.data = body
    response.content_type = PROBLEM_CONTENT_TYPE
    return response
