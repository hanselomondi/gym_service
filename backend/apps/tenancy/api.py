from __future__ import annotations

from typing import Any

from django_filters import rest_framework as filters
from drf_spectacular.utils import extend_schema, extend_schema_field, extend_schema_view
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts.models import User
from apps.accounts.phone import InvalidPhoneNumber, normalise_phone
from apps.core.api.serializers import AvailableTransitionsField, TenantModelSerializer
from apps.core.api.viewsets import TenantViewSet
from apps.messaging.models import Channel, ContactChannel

from .models import GymMembership, Invitation, Role
from .onboarding import NewPerson, onboard_person, resend_invitation


class MemberUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "first_name", "last_name", "email", "phone_number", "username"]
        read_only_fields = fields


class InvitationSummarySerializer(serializers.ModelSerializer):
    """The latest set-password link sent to someone who hasn't activated yet."""

    state = serializers.ChoiceField(
        source="display_state",
        choices=["pending", "expired", "accepted", "revoked"],
        read_only=True,
        help_text="`expired` is a pending link past `expires_at`.",
    )
    sent_at = serializers.DateTimeField(source="created_at", read_only=True)

    class Meta:
        model = Invitation
        fields = ["channel", "recipient", "sent_at", "expires_at", "state"]
        read_only_fields = fields


class GymMembershipSerializer(TenantModelSerializer):
    user = MemberUserSerializer(read_only=True)
    available_transitions = AvailableTransitionsField()
    invitation = serializers.SerializerMethodField()

    class Meta:
        model = GymMembership
        fields = ["id", "user", "role", "state", "available_transitions", "invitation", "created_at", "updated_at"]
        read_only_fields = ["id", "user", "state", "created_at", "updated_at"]

    @extend_schema_field(InvitationSummarySerializer(allow_null=True))
    def get_invitation(self, membership: GymMembership) -> dict[str, Any] | None:
        """Only for people who haven't activated yet; null otherwise."""
        if membership.state != GymMembership.State.INVITED:
            return None
        latest = next(iter(membership.invitations.all()), None)  # prefetched, newest first
        return InvitationSummarySerializer(latest).data if latest else None


class OnboardPersonSerializer(serializers.Serializer):
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150)
    phone_number = serializers.CharField(
        max_length=32, required=False, allow_blank=True, help_text="Any common form, e.g. 0712 345 678 or +254712345678"
    )
    email = serializers.EmailField(required=False, allow_blank=True)
    role = serializers.ChoiceField(choices=Role.choices)
    visit_request = serializers.UUIDField(
        required=False,
        allow_null=True,
        help_text=(
            'The visit request this person came from ("Onboard as member"). It becomes '
            "`joined`. Without it, a recent request with the same phone number is linked."
        ),
    )
    channel = serializers.ChoiceField(
        choices=ContactChannel.choices,
        help_text="How to send the set-password link (or the 'you've been added' message)",
    )

    def validate_phone_number(self, value: str) -> str:
        if not value.strip():
            return ""
        try:
            return normalise_phone(value)
        except InvalidPhoneNumber as exc:
            raise serializers.ValidationError(str(exc)) from exc

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        phone, email = attrs.get("phone_number", ""), attrs.get("email", "")
        if not phone and not email:
            raise serializers.ValidationError({"phone_number": "Add a phone number or an email."})
        if attrs["channel"] == Channel.SMS and not phone:
            raise serializers.ValidationError({"channel": "Add a phone number to send by SMS, or choose email."})
        if attrs["channel"] == Channel.EMAIL and not email:
            raise serializers.ValidationError({"channel": "Add an email to send by email, or choose SMS."})
        return attrs


class ResendInvitationSerializer(serializers.Serializer):
    channel = serializers.ChoiceField(
        choices=ContactChannel.choices, required=False, help_text="Defaults to the channel of the last link"
    )


class GymMembershipFilter(filters.FilterSet):
    class Meta:
        model = GymMembership
        fields = ["role", "state"]


@extend_schema_view(
    list=extend_schema(summary="List people in this gym", tags=["memberships"]),
    retrieve=extend_schema(summary="Get one person's membership of this gym", tags=["memberships"]),
    partial_update=extend_schema(summary="Change a person's role", tags=["memberships"]),
    transition=extend_schema(tags=["memberships"]),
)
class GymMembershipViewSet(TenantViewSet):
    """People in a gym and their roles."""

    model = GymMembership
    serializer_class = GymMembershipSerializer
    filterset_class = GymMembershipFilter
    fsm_field_name = "state"
    http_method_names = ["get", "patch", "post", "head", "options"]
    read_roles = {Role.ADMIN}
    write_roles = {Role.ADMIN}

    def get_queryset(self):
        return super().get_queryset().select_related("user").prefetch_related("invitations")

    @extend_schema(
        summary="Onboard a person",
        description=(
            "Adds someone to this gym with a role.\n\n"
            "- **New person**: creates their login and sends a set-password link by the chosen "
            "channel, valid for 48 hours. The membership is `invited` until they use it.\n"
            "- **Existing account** (matched by phone or email, e.g. a member of another gym): "
            "adds them straight away as `active` and tells them by the chosen channel.\n\n"
            "A new member's visit request (`visit_request`, or a recent one with the same phone "
            "number) becomes `joined`.\n\n"
            "Errors: 409 `already-a-member`, 409 `contact-conflict` (the phone and the email belong "
            "to different accounts), 409 `visit-not-joinable`, 503 `identity-provider-unavailable` "
            "(nothing was changed)."
        ),
        request=OnboardPersonSerializer,
        responses={201: GymMembershipSerializer},
        tags=["memberships"],
    )
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        data = OnboardPersonSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        fields = dict(data.validated_data)
        from_visit = fields.pop("visit_request", None)
        membership = onboard_person(
            request.gym,  # type: ignore[attr-defined]
            request.user,  # type: ignore[arg-type]
            NewPerson(**fields),
            from_visit=from_visit,
        )
        return Response(self._fresh(membership), status=status.HTTP_201_CREATED)

    @extend_schema(
        summary="Send a new set-password link",
        description=(
            "For someone who hasn't set their password yet (`invited`). The previous link stops "
            "working. Errors: 409 `not-invited`."
        ),
        request=ResendInvitationSerializer,
        responses={200: GymMembershipSerializer},
        tags=["memberships"],
    )
    @action(detail=True, methods=["post"], url_path="resend-invitation")
    def resend_invitation(self, request: Request, pk: str | None = None) -> Response:
        body = ResendInvitationSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        membership = self.get_object()
        resend_invitation(membership, request.user, body.validated_data.get("channel"))  # type: ignore[arg-type]
        return Response(self._fresh(membership))

    def _fresh(self, membership: GymMembership) -> dict[str, Any]:
        membership = self.get_queryset().get(pk=membership.pk)
        return self.get_serializer(membership).data
