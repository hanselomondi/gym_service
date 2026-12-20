"""OpenAPI customisation: document the X-Gym header and the error format on every tenant endpoint."""

from typing import Any

from django.conf import settings
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from drf_spectacular.openapi import AutoSchema
from drf_spectacular.utils import OpenApiParameter
from rest_framework import serializers

GYM_HEADER = OpenApiParameter(
    name="X-Gym",
    type=str,
    location=OpenApiParameter.HEADER,
    required=False,
    description=(
        "Slug of the gym this request acts on, e.g. `ironworks`. Optional when the request is "
        "sent to the gym's own host name (`ironworks.gymplatform.co.ke`)."
    ),
)


class ProblemSerializer(serializers.Serializer):
    """RFC 9457 problem details. Switch on `type`; it is stable across releases."""

    type = serializers.URLField(help_text="Stable error code as a URI, e.g. …/errors/invalid-transition")
    title = serializers.CharField()
    status = serializers.IntegerField()
    detail = serializers.CharField(required=False)
    instance = serializers.CharField(required=False, allow_null=True)
    # DRF moves declared fields off the class, so this does not shadow Serializer.errors at runtime.
    errors = serializers.DictField(  # type: ignore[assignment]
        child=serializers.ListField(child=serializers.CharField()),
        required=False,
        help_text="Field-level messages, only for validation-error.",
    )
    current_state = serializers.CharField(required=False, help_text="Only for invalid-transition.")


_ERROR_DESCRIPTIONS = {
    "400": "Invalid request (`validation-error`, `gym-required`, `malformed-request`).",
    "401": "Missing or invalid access token (`not-authenticated`, `authentication-failed`).",
    "403": "Your role does not allow this (`forbidden`).",
    "404": "Not found, or it belongs to another gym (`not-found`, `gym-not-found`).",
    "409": "The object's current state does not allow this transition (`invalid-transition`).",
}


class PlatformAutoSchema(AutoSchema):
    def _get_response_bodies(self, direction="response"):
        responses = super()._get_response_bodies(direction)
        problem = self.resolve_serializer(ProblemSerializer, "response").ref
        codes = ["400", "401", "403", "404"]
        if getattr(self.view, "action", None) == "transition":
            codes.append("409")
        for code in codes:
            responses.setdefault(
                code,
                {
                    "description": _ERROR_DESCRIPTIONS[code],
                    "content": {"application/problem+json": {"schema": problem}},
                },
            )
        return responses

    def get_override_parameters(self):
        params = list(super().get_override_parameters())
        from apps.core.api.viewsets import TenantViewSet

        if isinstance(self.view, TenantViewSet):
            params.append(GYM_HEADER)
        return params


class OIDCAuthenticationScheme(OpenApiAuthenticationExtension):
    target_class = "apps.accounts.authentication.OIDCAuthentication"
    name = "oidcBearer"

    def get_security_definition(self, auto_schema):
        return {
            "type": "http",
            "scheme": "bearer",
            "bearerFormat": "JWT",
            "description": "Access token from the platform's OIDC provider (Keycloak).",
        }


DOCS_SIGN_IN = "docsSignIn"


def add_docs_sign_in(result: dict[str, Any], generator: Any, request: Any, public: bool) -> dict[str, Any]:
    """Let the docs page sign in through Keycloak when API_DOCS_OIDC_CLIENT_ID is set.

    Adds an authorization-code scheme as an alternative to the bearer token, only on the
    schema the docs page loads. The committed openapi.yaml is generated without a request, so
    it never depends on the environment. The endpoints are spelled out rather than discovered:
    with discovery, Swagger UI offers every grant Keycloak supports.
    """
    if request is None or not settings.API_DOCS_OIDC_CLIENT_ID:
        return result
    endpoints = f"{settings.OIDC_ISSUER}/protocol/openid-connect"
    result["components"].setdefault("securitySchemes", {})[DOCS_SIGN_IN] = {
        "type": "oauth2",
        "flows": {
            "authorizationCode": {
                "authorizationUrl": f"{endpoints}/auth",
                "tokenUrl": f"{endpoints}/token",
                "scopes": {"openid": "Sign in"},
            }
        },
        "description": (
            "Sign in with a demo user on this page (local and dev only). Requests then send "
            "the access token as a bearer token."
        ),
    }
    for operations in result["paths"].values():
        for operation in operations.values():
            security = operation.get("security", [])
            if {"oidcBearer": []} in security:
                security.append({DOCS_SIGN_IN: []})
    return result
