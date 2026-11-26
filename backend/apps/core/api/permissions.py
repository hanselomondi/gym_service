from __future__ import annotations

from typing import Any

from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.request import Request

from .errors import TenantRequired


def gym_role(request: Request) -> str | None:
    """The user's active role in the request's gym, cached on the request."""
    if not hasattr(request, "_gym_role"):
        from apps.tenancy.models import GymMembership

        gym = getattr(request, "gym", None)
        user = request.user
        role = None
        if gym is not None and user.is_authenticated:
            role = (
                GymMembership.all_tenants.filter(gym=gym, user=user, state=GymMembership.State.ACTIVE)
                .values_list("role", flat=True)
                .first()
            )
        request._gym_role = role  # type: ignore[attr-defined]
    return request._gym_role  # type: ignore[attr-defined]


class IsGymMember(BasePermission):
    """The request names a gym and the user has an active membership in it.

    A non-member gets 404 rather than 403 so gym slugs cannot be probed.
    """

    def has_permission(self, request: Request, view: Any) -> bool:
        if getattr(request, "gym", None) is None:
            raise TenantRequired()
        if getattr(request.user, "is_platform_admin", False):
            return True
        if gym_role(request) is None:
            from django.http import Http404

            raise Http404
        return True


class HasGymRole(BasePermission):
    """Role check per viewset: `read_roles` for safe methods, `write_roles` otherwise.

    Secure by default: both default to admins only. Viewsets loosen them explicitly.
    """

    message = "Your role in this gym does not allow this action."

    def has_permission(self, request: Request, view: Any) -> bool:
        if getattr(request.user, "is_platform_admin", False):
            return True
        roles = view.read_roles if request.method in SAFE_METHODS else view.write_roles
        return gym_role(request) in roles
