from drf_spectacular.utils import extend_schema, extend_schema_field
from rest_framework import serializers
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.tenancy.models import GymMembership

from .models import User


class MyGymSerializer(serializers.ModelSerializer):
    gym_slug = serializers.CharField(source="gym.slug")
    gym_name = serializers.CharField(source="gym.name")

    class Meta:
        model = GymMembership
        fields = ["id", "gym_slug", "gym_name", "role", "state"]


class MeSerializer(serializers.ModelSerializer):
    is_platform_admin = serializers.BooleanField(read_only=True)
    gyms = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "username", "email", "first_name", "last_name", "phone_number", "is_platform_admin", "gyms"]

    @extend_schema_field(MyGymSerializer(many=True))
    def get_gyms(self, user: User) -> list[dict]:
        memberships = (
            GymMembership.all_tenants.filter(user=user)
            .exclude(state=GymMembership.State.DEACTIVATED)
            .select_related("gym")
            .order_by("gym__name")
        )
        return MyGymSerializer(memberships, many=True).data  # type: ignore[return-value]


class MeView(APIView):
    """The signed-in user and the gyms they belong to. Needs no X-Gym header."""

    @extend_schema(responses=MeSerializer, summary="Current user", tags=["account"])
    def get(self, request: Request) -> Response:
        return Response(MeSerializer(request.user).data)
