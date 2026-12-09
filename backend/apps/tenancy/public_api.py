"""Unauthenticated, read-only gym profile for the public site.

This is the only part of the API that answers without a token, so it exposes
public marketing details only and never anything about members or staff.
"""

from __future__ import annotations

from drf_spectacular.utils import extend_schema
from rest_framework import generics, serializers
from rest_framework.permissions import AllowAny

from .models import Gym


class PublicGymSerializer(serializers.ModelSerializer):
    opening_hours = serializers.SerializerMethodField()

    class Meta:
        model = Gym
        fields = ["slug", "name", "tagline", "address", "phone", "opening_hours", "timezone"]
        read_only_fields = fields

    def get_opening_hours(self, gym: Gym) -> list[str]:
        return [line.strip() for line in gym.opening_hours.splitlines() if line.strip()]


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
