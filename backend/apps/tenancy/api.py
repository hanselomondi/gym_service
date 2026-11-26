from django_filters import rest_framework as filters
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import serializers

from apps.accounts.models import User
from apps.core.api.serializers import AvailableTransitionsField, TenantModelSerializer
from apps.core.api.viewsets import TenantViewSet

from .models import GymMembership, Role


class MemberUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "first_name", "last_name", "email", "phone_number"]
        read_only_fields = fields


class GymMembershipSerializer(TenantModelSerializer):
    user = MemberUserSerializer(read_only=True)
    available_transitions = AvailableTransitionsField()

    class Meta:
        model = GymMembership
        fields = ["id", "user", "role", "state", "available_transitions", "created_at", "updated_at"]
        read_only_fields = ["id", "user", "state", "created_at", "updated_at"]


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
    """People in a gym and their roles. Creating people arrives with onboarding (Phase 1)."""

    model = GymMembership
    serializer_class = GymMembershipSerializer
    filterset_class = GymMembershipFilter
    fsm_field_name = "state"
    http_method_names = ["get", "patch", "post", "head", "options"]
    read_roles = {Role.ADMIN}
    write_roles = {Role.ADMIN}

    def get_queryset(self):
        return super().get_queryset().select_related("user")

    def create(self, request, *args, **kwargs):  # POST only for transitions until onboarding exists
        from rest_framework.exceptions import MethodNotAllowed

        raise MethodNotAllowed("POST")
