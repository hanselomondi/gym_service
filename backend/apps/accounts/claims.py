"""Provider-specific claim locations, kept in one place.

Keycloak puts realm roles in `realm_access.roles` and organization membership
in `organization`. If the identity provider ever changes, only this module
should need to.
"""

from typing import Any


def platform_roles(claims: dict[str, Any]) -> set[str]:
    return set(claims.get("realm_access", {}).get("roles", []))


def organizations(claims: dict[str, Any]) -> set[str]:
    orgs = claims.get("organization", [])
    if isinstance(orgs, dict):  # Keycloak can emit {"alias": {...}}
        return set(orgs)
    return set(orgs)
