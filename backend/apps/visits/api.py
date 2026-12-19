"""Visit requests over HTTP.

* Admins list and answer them: `GET /visit-requests/`, and the generic transition
  endpoint (`confirm` takes the booked time in `visit_at`).
* Anyone can ask for a visit from a gym's public site:
  `POST /public/gyms/{slug}/visit-requests/`.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

import django_filters
from django.db.models import QuerySet
from django.http import Http404
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.phone import InvalidPhoneNumber, normalise_phone
from apps.core import tenant_context
from apps.core.api.pagination import CreatedCursorPagination
from apps.core.api.serializers import AvailableTransitionsField, TransitionRequestSerializer
from apps.core.api.throttling import VisitorRateThrottle
from apps.core.api.viewsets import TenantViewSet
from apps.tenancy.models import Gym, Role

from . import services
from .models import CLOSED_STATES, PartOfDay, VisitRequest, VisitState

# --- Admin ------------------------------------------------------------------------------


class VisitRequestSerializer(serializers.ModelSerializer):
    available_transitions = AvailableTransitionsField()

    class Meta:
        model = VisitRequest
        fields = [
            "id",
            "name",
            "phone_number",
            "preferred_day",
            "part_of_day",
            "state",
            "visit_at",
            "membership",
            "available_transitions",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class VisitTransitionRequestSerializer(TransitionRequestSerializer):
    visit_at = serializers.DateTimeField(
        required=False,
        help_text="For `confirm` only, and required there: the time the visit is booked for, in the future.",
    )


class VisitSummarySerializer(serializers.Serializer):
    new = serializers.IntegerField(help_text="Waiting for an answer.")
    confirmed = serializers.IntegerField(help_text="Booked, not visited yet.")
    visited = serializers.IntegerField()
    closed = serializers.IntegerField(help_text="Joined, declined, no-show or expired.")
    waiting_over_a_day = serializers.IntegerField(help_text="New requests older than 24 hours.")
    visited_last_30_days = serializers.IntegerField(help_text="Visited and not (yet) joined.")
    came_last_30_days = serializers.IntegerField(
        help_text="Came in for a booked visit in the last 30 days (visited, or joined since)."
    )
    joined_after_visit_last_30_days = serializers.IntegerField(
        help_text="Of those, how many joined as members: the visit conversion."
    )


# Each tab's states, and its order: the field the cursor pages by.
TABS = {
    "new": ([VisitState.NEW], "created_at"),  # oldest first: answer them in order
    "booked": ([VisitState.CONFIRMED], "visit_at"),  # soonest first
    "visited": ([VisitState.VISITED], "-visit_at"),
    "closed": (list(CLOSED_STATES), "-updated_at"),
}


class VisitTabPagination(CreatedCursorPagination):
    """Cursor pages in the order of the `tab` asked for (newest first without one)."""

    def get_ordering(self, request: Request, queryset: QuerySet, view: Any) -> tuple[str, ...]:
        tab = request.query_params.get("tab", "")
        return (TABS[tab][1],) if tab in TABS else super().get_ordering(request, queryset, view)


class VisitRequestFilter(django_filters.FilterSet):
    tab = django_filters.ChoiceFilter(
        choices=[(t, t) for t in TABS],
        method="filter_tab",
        help_text=(
            "new, booked (confirmed), visited, or closed (joined, declined, no-show, expired). Sorted for that tab."
        ),
    )

    class Meta:
        model = VisitRequest
        fields = ["state"]

    def filter_tab(self, queryset: QuerySet, name: str, value: str) -> QuerySet:
        return queryset.filter(state__in=TABS[value][0])


@extend_schema_view(
    transition=extend_schema(
        request=VisitTransitionRequestSerializer,
        description=(
            "Runs the named transition; valid names are in `available_transitions`. `confirm` "
            "needs `visit_at` and texts the visitor the time (confirming again moves the visit "
            "and texts again). `decline` texts the visitor too. `no_show` is only offered once "
            "the time has passed. Errors: 400 `visit-time-required`, `visit-time-in-past`; "
            "409 `invalid-transition`."
        ),
    )
)
class VisitRequestViewSet(TenantViewSet):
    """Requests to visit from the gym's public site. Admins answer them."""

    model = VisitRequest
    serializer_class = VisitRequestSerializer
    filterset_class = VisitRequestFilter
    pagination_class = VisitTabPagination
    fsm_field_name = "state"
    transition_request_serializer = VisitTransitionRequestSerializer
    http_method_names = ["get", "post", "head", "options"]
    read_roles = {Role.ADMIN}
    write_roles = {Role.ADMIN}

    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        raise Http404  # visitors ask through the public endpoint; admins don't create requests

    def perform_transition(
        self, obj: VisitRequest, transition: str, *, by: Any, reason: str, data: dict[str, Any]
    ) -> VisitRequest:
        if transition == "confirm":
            return services.confirm_visit(obj, visit_at=data.get("visit_at"), by=by, reason=reason)
        if transition == "decline":
            return services.decline_visit(obj, by=by, reason=reason)
        return super().perform_transition(obj, transition, by=by, reason=reason, data=data)

    @extend_schema(summary="Counts for the Visit requests page", responses=VisitSummarySerializer)
    @action(detail=False, methods=["get"])
    def summary(self, request: Request) -> Response:
        return Response(VisitSummarySerializer(asdict(services.summary())).data)


# --- Public -----------------------------------------------------------------------------


class PublicVisitRequestSerializer(serializers.Serializer):
    name = serializers.CharField(min_length=2, max_length=80)
    phone_number = serializers.CharField(max_length=30, help_text="Kenyan numbers may be local: 0712 345 678.")
    preferred_day = serializers.DateField(
        help_text="One of the gym's `visit_days` (today and the next 13 days, gym time)."
    )
    part_of_day = serializers.ChoiceField(choices=PartOfDay.choices)
    website = serializers.CharField(
        required=False,
        allow_blank=True,
        write_only=True,
        help_text="Leave empty. A field people never see; forms that fill it are treated as spam.",
    )

    def validate_name(self, value: str) -> str:
        return " ".join(value.split())

    def validate_phone_number(self, value: str) -> str:
        try:
            return normalise_phone(value)
        except InvalidPhoneNumber as exc:
            raise serializers.ValidationError(str(exc)) from exc


@extend_schema(
    summary="Ask to visit a gym",
    description=(
        "From the gym's public site. The gym's admins confirm a time by SMS. Asking again with "
        "the same number before they answer updates the request. Rate-limited per visitor. "
        "Errors: 400 `visit-day-unavailable`, 409 `visit-already-booked`, 429 "
        "`too-many-visit-requests` (the gym's daily limit) and 429 throttled."
    ),
    request=PublicVisitRequestSerializer,
    responses={201: PublicVisitRequestSerializer},
    tags=["public"],
    auth=[],
)
class PublicVisitRequestView(APIView):
    permission_classes = [AllowAny]
    authentication_classes: list = []
    throttle_classes = [VisitorRateThrottle]
    throttle_scope = "visit-requests"

    def post(self, request: Request, slug: str) -> Response:
        gym = Gym.objects.filter(slug=slug, is_active=True).first()
        if gym is None:
            raise Http404
        body = PublicVisitRequestSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = dict(body.validated_data)
        if data.pop("website", ""):  # spam trap: answer as usual, keep nothing
            return Response(PublicVisitRequestSerializer(data).data, status=status.HTTP_201_CREATED)
        with tenant_context.use_gym(gym):
            visit = services.request_visit(gym, **data)
        return Response(PublicVisitRequestSerializer(visit).data, status=status.HTTP_201_CREATED)
