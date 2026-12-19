"""The parts of the API that answer without a token.

* The gym profile for the public site: public marketing details only, never anything
  about members or staff.
* Set-password links: the link's token is the credential.
"""

from __future__ import annotations

from datetime import date

from drf_spectacular.utils import extend_schema
from rest_framework import generics, serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api.throttling import VisitorRateThrottle

from .models import Gym
from .onboarding import accept_invitation, find_invitation, link_state


class PublicGymSerializer(serializers.ModelSerializer):
    opening_hours = serializers.SerializerMethodField()
    visit_days = serializers.SerializerMethodField(
        help_text="Days a visitor can ask to visit (today and the next 13, gym time)."
    )

    class Meta:
        model = Gym
        fields = [
            "slug",
            "name",
            "tagline",
            "address",
            "phone",
            "opening_hours",
            "timezone",
            "student_age_limit",
            "visit_days",
        ]
        read_only_fields = fields

    def get_opening_hours(self, gym: Gym) -> list[str]:
        return [line.strip() for line in gym.opening_hours.splitlines() if line.strip()]

    def get_visit_days(self, gym: Gym) -> list[date]:
        from apps.visits.services import bookable_days

        return bookable_days(gym)


@extend_schema(
    summary="Public gym profile",
    description="Name, address, phone and opening hours for a gym's public site. No authentication.",
    tags=["public"],
    auth=[],
)
class PublicGymView(generics.RetrieveAPIView):
    serializer_class = PublicGymSerializer
    permission_classes = [AllowAny]
    authentication_classes: list = []  # a stale token must not turn a public page into a 401
    lookup_field = "slug"
    queryset = Gym.objects.filter(is_active=True)


# --- Set-password links ----------------------------------------------------------------
# Public because the person has no password yet; the link's token is the credential.
# Tokens are 256 random bits, so guessing one is hopeless; the endpoints are also
# throttled per visitor IP (see apps/core/api/throttling.py).


class PublicInvitationSerializer(serializers.Serializer):
    state = serializers.ChoiceField(
        choices=["valid", "expired", "used"],
        help_text="`used`: the password was already set, or a newer link replaced this one.",
    )
    gym_name = serializers.CharField()
    gym_slug = serializers.CharField()
    first_name = serializers.CharField()
    username = serializers.CharField(help_text="What the person types on the sign-in page")
    expires_at = serializers.DateTimeField()


class AcceptInvitationSerializer(serializers.Serializer):
    password = serializers.CharField(
        min_length=1, max_length=256, trim_whitespace=False, style={"input_type": "password"}
    )


class _InvitationView(APIView):
    permission_classes = [AllowAny]
    authentication_classes: list = []
    throttle_classes = [VisitorRateThrottle]
    throttle_scope = "invitations"


@extend_schema(
    summary="Look up a set-password link",
    description="What the activation page shows for a link. 404 `invitation-not-found` for unknown links.",
    responses=PublicInvitationSerializer,
    tags=["public"],
    auth=[],
)
class PublicInvitationView(_InvitationView):
    def get(self, request: Request, token: str) -> Response:
        invitation = find_invitation(token)
        user = invitation.membership.user
        return Response(
            PublicInvitationSerializer(
                {
                    "state": link_state(invitation),
                    "gym_name": invitation.gym.name,
                    "gym_slug": invitation.gym.slug,
                    "first_name": user.first_name,
                    "username": user.username,
                    "expires_at": invitation.expires_at,
                }
            ).data
        )


@extend_schema(
    summary="Set a password from a link",
    description=(
        "Sets the person's password and activates their membership. The link then stops "
        "working. Errors: 400 `password-rejected` (with the rule in `detail`), 404 "
        "`invitation-not-found`, 410 `invitation-expired`, 410 `invitation-used`."
    ),
    request=AcceptInvitationSerializer,
    responses={204: None},
    tags=["public"],
    auth=[],
)
class AcceptInvitationView(_InvitationView):
    def post(self, request: Request, token: str) -> Response:
        body = AcceptInvitationSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        accept_invitation(token, body.validated_data["password"])
        return Response(status=status.HTTP_204_NO_CONTENT)
