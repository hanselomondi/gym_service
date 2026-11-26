"""Resolve the gym (tenant) for each request and put it in context.

Order of precedence:
1. `X-Gym: <slug>` header (third-party clients, the Next.js server);
2. the request host: a gym's custom domain, or `<slug>.<PLATFORM_BASE_DOMAIN>`.

`/admin/` runs with platform-wide access (staff only). Other requests with no
gym run with no tenant in context, so tenant-scoped queries fail loudly.
"""

from __future__ import annotations

from collections.abc import Callable

from django.conf import settings
from django.http import HttpRequest, HttpResponse, JsonResponse

from apps.core import tenant_context
from apps.core.api.errors import PROBLEM_CONTENT_TYPE, TenantNotFound

from .models import Gym


def _slug_from_host(host: str) -> str | None:
    base = settings.PLATFORM_BASE_DOMAIN.lower()
    host = host.lower()
    if host.endswith("." + base):
        sub = host[: -len(base) - 1]
        if sub and "." not in sub and sub not in {"www", "api", "auth", "docs"}:
            return sub
    return None


def resolve_gym(request: HttpRequest) -> tuple[Gym | None, bool]:
    """Return (gym, was_requested). was_requested is True if the client named a gym."""
    slug = request.headers.get("X-Gym", "").strip().lower()
    if slug:
        return Gym.objects.filter(slug=slug, is_active=True).first(), True

    host = request.get_host().split(":")[0].lower()
    gym = Gym.objects.filter(custom_domain=host, is_active=True).first()
    if gym is not None:
        return gym, True
    slug_from_host = _slug_from_host(host)
    if slug_from_host:
        return Gym.objects.filter(slug=slug_from_host, is_active=True).first(), True
    return None, False


class TenantMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        if request.path.startswith("/admin/"):
            request.gym = None  # type: ignore[attr-defined]
            with tenant_context.all_tenants():
                return self.get_response(request)

        gym, requested = resolve_gym(request)
        if requested and gym is None and request.path.startswith("/api/"):
            err = TenantNotFound()
            return JsonResponse(
                {
                    "type": f"{settings.ERROR_DOCS_BASE_URL}{err.code}",
                    "title": err.title,
                    "status": err.status_code,
                    "detail": str(err.detail),
                    "instance": request.get_full_path(),
                },
                status=err.status_code,
                content_type=PROBLEM_CONTENT_TYPE,
            )

        request.gym = gym  # type: ignore[attr-defined]
        with tenant_context.use_gym(gym):
            return self.get_response(request)
