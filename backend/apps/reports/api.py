"""GET /api/v1/dashboard/: the figures on a gym's admin dashboard."""

from __future__ import annotations

from typing import ClassVar

from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api.permissions import HasGymRole, IsGymMember
from apps.subscriptions.models import PlanCategory
from apps.tenancy.models import Role

from . import services


class BucketSerializer(serializers.Serializer):
    start = serializers.DateField(help_text="First day of the week (Monday), month or year.")
    count = serializers.IntegerField()


class RevenueMonthSerializer(serializers.Serializer):
    month = serializers.DateField(help_text="First day of the month.")
    mpesa_kes = serializers.IntegerField(help_text="Paid by M-Pesa (prompt or code), whole shillings.")
    cash_kes = serializers.IntegerField()


class PlanSegmentSerializer(serializers.Serializer):
    category = serializers.ChoiceField(choices=PlanCategory.choices)
    name = serializers.CharField(help_text="The category's display name.")
    memberships = serializers.IntegerField(help_text="A family membership counts once.")
    people = serializers.IntegerField(help_text="Everyone those memberships cover today.")


class AttentionSerializer(serializers.Serializer):
    visits_waiting = serializers.IntegerField(help_text="Visit requests waiting for an answer.")
    visits_waiting_over_a_day = serializers.IntegerField()
    prompts_stuck = serializers.IntegerField(
        help_text="M-Pesa prompts still unanswered after 3 minutes. Checking them finds out what happened."
    )
    expiring_soon = serializers.IntegerField(help_text="Memberships ending within 7 days.")
    refunds_to_send = serializers.IntegerField(
        help_text="Event fees owed back because the gym cancelled the spot or the event."
    )
    equipment_out_of_service = serializers.IntegerField(help_text="Equipment under maintenance.")
    stock_to_reorder = serializers.IntegerField(help_text="Stock items below their reorder level.")


class DashboardSerializer(serializers.Serializer):
    today = serializers.DateField(help_text="Today in the gym's time zone.")
    signups_total = serializers.IntegerField(help_text="Members who have ever paid (first paid payment).")
    signups_this_month = serializers.IntegerField()
    signups_by_week = BucketSerializer(many=True, help_text="The last 12 weeks, oldest first.")
    signups_by_month = BucketSerializer(many=True, help_text="The last 12 months, oldest first.")
    signups_by_year = BucketSerializer(many=True, help_text="Every year since the first sign-up.")
    active_total = serializers.IntegerField(help_text="Memberships with a paid period covering today.")
    active_a_month_ago = serializers.IntegerField(help_text="The same, on this day last month.")
    active_by_plan = PlanSegmentSerializer(many=True, help_text="Plan categories with any active memberships.")
    revenue_by_month = RevenueMonthSerializer(many=True, help_text="The last 12 months, oldest first.")
    expiring_soon = serializers.IntegerField()
    visits_came_last_30_days = serializers.IntegerField()
    visits_joined_last_30_days = serializers.IntegerField()
    attention = AttentionSerializer()


class DashboardView(APIView):
    permission_classes = [IsAuthenticated, IsGymMember, HasGymRole]
    read_roles: ClassVar[set[str]] = {Role.ADMIN}
    write_roles: ClassVar[set[str]] = set()

    @extend_schema(
        summary="Dashboard",
        description=(
            "The gym's headline numbers for admins, in the gym's time zone.\n\n"
            "- **Sign-up**: a member's first paid payment. People onboarded who haven't paid "
            "yet don't count.\n"
            "- **Active**: memberships with a paid period covering the day, counted once each "
            "(a family membership too); `people` counts everyone they cover.\n"
            "- **Revenue**: paid payments by the day they were paid. Voided ones don't count."
        ),
        responses=DashboardSerializer,
        tags=["reports"],
    )
    def get(self, request: Request) -> Response:
        report = services.dashboard(request.gym)  # type: ignore[attr-defined]
        return Response(DashboardSerializer(report).data)
