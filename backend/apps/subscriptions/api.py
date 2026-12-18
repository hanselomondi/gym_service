from __future__ import annotations

from datetime import date
from typing import Any

from django.db.models import Count, Q
from django.http import Http404
from django_filters import rest_framework as filters
from drf_spectacular.utils import extend_schema, extend_schema_field, extend_schema_view
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.phone import InvalidPhoneNumber, normalise_phone
from apps.core.api.errors import ProblemError
from apps.core.api.permissions import IsGymMember
from apps.core.api.serializers import AvailableTransitionsField, TenantModelSerializer
from apps.core.api.viewsets import TenantViewSet
from apps.tenancy.api import MemberUserSerializer
from apps.tenancy.models import Gym, GymMembership, Role

from . import services
from .models import (
    OPEN_SUBSCRIPTION_STATES,
    Dependant,
    DependantState,
    Eligibility,
    EligibilityRule,
    Plan,
    PlanState,
    Subscription,
    SubscriptionPeriod,
)

ALL_ROLES = {Role.ADMIN, Role.INSTRUCTOR, Role.STAFF, Role.CLIENT}


def _days_left(ends_on: date | None, today: date) -> int | None:
    """Days of access left, counting today; 0 once the last day has passed."""
    if ends_on is None:
        return None
    return max((ends_on - today).days + 1, 0)


# --- Plans -----------------------------------------------------------------------------


class PlanSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = Plan
        fields = ["id", "name", "category", "duration_count", "duration_unit", "price_kes", "max_seats", "eligibility"]
        read_only_fields = fields


class PlanSerializer(TenantModelSerializer):
    graduates_to = serializers.PrimaryKeyRelatedField(queryset=Plan.all_tenants.all(), required=False, allow_null=True)
    replaced_by = PlanSummarySerializer(read_only=True)
    subscriber_count = serializers.SerializerMethodField(help_text="Open subscriptions on this plan.")
    available_transitions = AvailableTransitionsField()

    class Meta:
        model = Plan
        fields = [
            "id",
            "name",
            "description",
            "category",
            "duration_count",
            "duration_unit",
            "price_kes",
            "max_seats",
            "eligibility",
            "graduates_to",
            "is_public",
            "state",
            "replaced_by",
            "subscriber_count",
            "available_transitions",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "state", "replaced_by", "subscriber_count", "created_at", "updated_at"]

    def get_subscriber_count(self, plan: Plan) -> int:
        annotated = getattr(plan, "subscriber_count", None)  # set by the viewset's queryset
        return annotated if annotated is not None else plan.open_subscriptions().count()

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        attrs = super().validate(attrs)
        current = self.instance

        def value(name: str) -> Any:
            return attrs[name] if name in attrs else getattr(current, name, None)

        services.check_plan_rules(
            plan=current,
            eligibility=value("eligibility") or "",
            graduates_to=value("graduates_to"),
            max_seats=value("max_seats") or 1,
        )
        return attrs


class RetirePlanSerializer(serializers.Serializer):
    replacement = serializers.PrimaryKeyRelatedField(
        queryset=Plan.all_tenants.all(),
        required=False,
        allow_null=True,
        help_text="Where people on this plan move at their next renewal. Required if anyone is on it.",
    )
    reason = serializers.CharField(required=False, allow_blank=True, max_length=2000)


class PlanFilter(filters.FilterSet):
    class Meta:
        model = Plan
        fields = ["state", "category"]


@extend_schema_view(
    list=extend_schema(summary="List this gym's plans", tags=["plans"]),
    retrieve=extend_schema(summary="Get a plan", tags=["plans"]),
    create=extend_schema(summary="Create a plan", tags=["plans"]),
    partial_update=extend_schema(
        summary="Edit a plan",
        description="A price change applies to periods bought afterwards; nobody's current period changes.",
        tags=["plans"],
    ),
    transition=extend_schema(tags=["plans"]),
)
class PlanViewSet(TenantViewSet):
    """What a gym sells. Admins only; the public list is `public/gyms/{slug}/plans/`."""

    model = Plan
    serializer_class = PlanSerializer
    filterset_class = PlanFilter
    fsm_field_name = "state"
    http_method_names = ["get", "post", "patch", "head", "options"]
    ordering_fields = ["price_kes", "name", "created_at"]

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .select_related("replaced_by")
            .annotate(
                subscriber_count=Count("subscriptions", filter=Q(subscriptions__state__in=OPEN_SUBSCRIPTION_STATES))
            )
        )

    @extend_schema(
        summary="Retire a plan",
        description=(
            "Stops offering the plan. People on it keep their current period and move to "
            "`replacement` at their next renewal. 400 `replacement-required` if people are on it "
            "and no replacement is given."
        ),
        request=RetirePlanSerializer,
        responses=PlanSerializer,
        tags=["plans"],
    )
    @action(detail=True, methods=["post"])
    def retire(self, request: Request, pk: str | None = None) -> Response:
        body = RetirePlanSerializer(data=request.data, context=self.get_serializer_context())
        body.is_valid(raise_exception=True)
        replacement = body.validated_data.get("replacement")
        if replacement is not None and replacement.gym_id != request.gym.id:  # type: ignore[attr-defined]
            raise serializers.ValidationError({"replacement": "Not found."})
        plan = services.retire_plan(
            self.get_object(), by=request.user, replacement=replacement, reason=body.validated_data.get("reason", "")
        )
        return Response(self.get_serializer(self.get_queryset().get(pk=plan.pk)).data)


# --- Eligibility -------------------------------------------------------------------------


class EligibilitySerializer(serializers.ModelSerializer):
    valid_today = serializers.SerializerMethodField(help_text="Valid today (verified and not past valid_until).")
    available_transitions = AvailableTransitionsField()

    class Meta:
        model = Eligibility
        fields = [
            "id",
            "user",
            "rule",
            "id_type",
            "id_last4",
            "date_of_birth",
            "valid_until",
            "state",
            "valid_today",
            "available_transitions",
            "created_at",
        ]
        read_only_fields = fields

    def get_valid_today(self, obj: Eligibility) -> bool:
        return obj.is_valid_on(services.gym_today(obj.gym))


class AddEligibilitySerializer(serializers.Serializer):
    member = serializers.PrimaryKeyRelatedField(
        queryset=GymMembership.all_tenants.all(), help_text="The person's membership id (from People)."
    )
    rule = serializers.ChoiceField(choices=EligibilityRule.choices)
    id_type = serializers.CharField(max_length=40)
    id_last4 = serializers.RegexField(r"^[A-Za-z0-9]{1,4}$", help_text="Only the last 4 characters of the ID.")
    date_of_birth = serializers.DateField(required=False, allow_null=True, help_text="Required for the age rule.")
    card_expiry = serializers.DateField(
        required=False, allow_null=True, help_text="Student ID: the card's expiry. Without one, 12 months from today."
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs["rule"] == EligibilityRule.AGE_UNDER and not attrs.get("date_of_birth"):
            raise serializers.ValidationError({"date_of_birth": "Needed to check the age."})
        return attrs


class EligibilityFilter(filters.FilterSet):
    member = filters.UUIDFilter(method="filter_member", help_text="A person's membership id (from People).")

    class Meta:
        model = Eligibility
        fields = ["state", "rule"]

    def filter_member(self, queryset, name, value):
        return queryset.filter(user__gym_memberships__id=value)


class NotEligibleAge(ProblemError):
    status_code = status.HTTP_400_BAD_REQUEST
    code = "over-age-limit"
    title = "Over the age limit"
    default_detail = "This person is already over the gym's age limit for student plans."


@extend_schema_view(
    list=extend_schema(summary="List eligibility proofs", tags=["eligibility"]),
    retrieve=extend_schema(summary="Get an eligibility proof", tags=["eligibility"]),
    transition=extend_schema(tags=["eligibility"]),
)
class EligibilityViewSet(TenantViewSet):
    """Proof, checked in person, that someone may use student plans."""

    model = Eligibility
    serializer_class = EligibilitySerializer
    filterset_class = EligibilityFilter
    fsm_field_name = "state"
    http_method_names = ["get", "post", "head", "options"]

    @extend_schema(
        summary="Record an eligibility proof",
        description=(
            "Records an ID an admin has checked in person. Only the ID type and its last 4 "
            "characters are kept. Valid until: a student ID's expiry (12 months from today if it "
            "has none), or the day before the person reaches the gym's age limit."
        ),
        request=AddEligibilitySerializer,
        responses={201: EligibilitySerializer},
        tags=["eligibility"],
    )
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        body = AddEligibilitySerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        gym: Gym = request.gym  # type: ignore[attr-defined]
        member = data["member"]
        if member.gym_id != gym.id:
            raise serializers.ValidationError({"member": "Not found."})
        today = services.gym_today(gym)
        valid_until = services.eligibility_valid_until(
            data["rule"],
            today=today,
            card_expiry=data.get("card_expiry"),
            date_of_birth=data.get("date_of_birth"),
            age_limit=gym.student_age_limit,
        )
        if valid_until < today:
            if data["rule"] == EligibilityRule.AGE_UNDER:
                raise NotEligibleAge()
            raise serializers.ValidationError({"card_expiry": "This card has already expired."})
        proof = Eligibility.objects.create(
            gym=gym,
            user=member.user,
            rule=data["rule"],
            id_type=data["id_type"],
            id_last4=data["id_last4"],
            date_of_birth=data.get("date_of_birth"),
            valid_until=valid_until,
            verified_by=request.user,
        )
        return Response(self.get_serializer(proof).data, status=status.HTTP_201_CREATED)


# --- Subscriptions ------------------------------------------------------------------------


class PeriodSerializer(serializers.ModelSerializer):
    plan_name = serializers.CharField(source="plan_snapshot.name", read_only=True)
    seats = serializers.SerializerMethodField()

    class Meta:
        model = SubscriptionPeriod
        fields = ["id", "starts_on", "ends_on", "plan_name", "price_kes", "seats"]
        read_only_fields = fields

    def get_seats(self, period: SubscriptionPeriod) -> list[str]:
        """Names of the people this period covers."""
        names = []
        for seat in period.seats.all():
            person = seat.user if seat.user_id else seat.dependant
            names.append(person.get_full_name() if seat.user_id else person.full_name)  # type: ignore[union-attr]
        return names


class DependantSerializer(serializers.ModelSerializer):
    available_transitions = AvailableTransitionsField()

    class Meta:
        model = Dependant
        fields = [
            "id",
            "subscription",
            "first_name",
            "last_name",
            "phone_number",
            "date_of_birth",
            "state",
            "available_transitions",
            "created_at",
        ]
        read_only_fields = ["id", "state", "available_transitions", "created_at"]
        extra_kwargs = {"subscription": {"queryset": Subscription.all_tenants.all()}}

    def validate_phone_number(self, value: str) -> str:
        if not value.strip():
            return ""
        try:
            return normalise_phone(value)
        except InvalidPhoneNumber as exc:
            raise serializers.ValidationError(str(exc)) from exc


class RenewalSerializer(serializers.Serializer):
    plan = PlanSummarySerializer()
    reason = serializers.ChoiceField(
        choices=["same", "replaced", "graduated"],
        help_text="`replaced`: the current plan was retired. `graduated`: no valid student proof.",
    )


class SubscriptionSerializer(serializers.ModelSerializer):
    holder = MemberUserSerializer(read_only=True)
    member = serializers.SerializerMethodField(help_text="The holder's membership id in this gym (People row).")
    plan = PlanSummarySerializer(read_only=True)
    days_left = serializers.SerializerMethodField()
    seats_used = serializers.SerializerMethodField()
    renewal = serializers.SerializerMethodField()
    current_period = serializers.SerializerMethodField()
    dependants = serializers.SerializerMethodField()
    available_transitions = AvailableTransitionsField()

    class Meta:
        model = Subscription
        fields = [
            "id",
            "holder",
            "member",
            "plan",
            "holder_uses_seat",
            "state",
            "ends_on",
            "days_left",
            "seats_used",
            "current_period",
            "renewal",
            "dependants",
            "available_transitions",
            "created_at",
        ]
        read_only_fields = fields

    def _today(self, sub: Subscription) -> date:
        return services.gym_today(sub.gym)

    def get_member(self, sub: Subscription) -> str | None:
        member = next((m for m in sub.holder.gym_memberships.all() if m.gym_id == sub.gym_id), None)
        return str(member.pk) if member else None

    def get_days_left(self, sub: Subscription) -> int | None:
        return _days_left(sub.ends_on, self._today(sub))

    def get_seats_used(self, sub: Subscription) -> int:
        return int(sub.holder_uses_seat) + sum(1 for d in sub.dependants.all() if d.state == DependantState.ACTIVE)

    @extend_schema_field(RenewalSerializer)
    def get_renewal(self, sub: Subscription) -> dict[str, Any]:
        """The plan and price the next period will use, worked out for its start date."""
        on = services.next_period_start(sub, self._today(sub))
        resolved = services.resolve_renewal_plan(sub, on)
        return {"plan": PlanSummarySerializer(resolved.plan).data, "reason": resolved.reason}

    @extend_schema_field(PeriodSerializer(allow_null=True))
    def get_current_period(self, sub: Subscription) -> dict[str, Any] | None:
        today = self._today(sub)
        periods = list(sub.periods.all())
        current = next((p for p in periods if p.starts_on <= today <= p.ends_on), None) or next(iter(periods), None)
        return PeriodSerializer(current).data if current else None

    @extend_schema_field(DependantSerializer(many=True))
    def get_dependants(self, sub: Subscription) -> list[dict[str, Any]]:
        active = [d for d in sub.dependants.all() if d.state == DependantState.ACTIVE]
        return DependantSerializer(active, many=True, context=self.context).data  # type: ignore[return-value]


class SubscriptionDetailSerializer(SubscriptionSerializer):
    periods = PeriodSerializer(many=True, read_only=True)

    class Meta(SubscriptionSerializer.Meta):
        fields = [*SubscriptionSerializer.Meta.fields, "periods"]
        read_only_fields = fields


class SubscribeSerializer(serializers.Serializer):
    member = serializers.PrimaryKeyRelatedField(
        queryset=GymMembership.all_tenants.all(), help_text="The person's membership id (from People)."
    )
    plan = serializers.PrimaryKeyRelatedField(queryset=Plan.all_tenants.all())
    holder_uses_seat = serializers.BooleanField(default=True)


class ChangePlanSerializer(serializers.Serializer):
    plan = serializers.PrimaryKeyRelatedField(queryset=Plan.all_tenants.all())
    reason = serializers.CharField(required=False, allow_blank=True, max_length=2000)


class SubscriptionFilter(filters.FilterSet):
    member = filters.UUIDFilter(method="filter_member", help_text="A person's membership id (from People).")
    search = filters.CharFilter(method="filter_search", help_text="Part of the holder's name, phone or email.")
    category = filters.CharFilter(field_name="plan__category")

    class Meta:
        model = Subscription
        fields = ["state", "plan", "holder"]

    def filter_member(self, queryset, name, value):
        return queryset.filter(holder__gym_memberships__id=value)

    def filter_search(self, queryset, name, value):
        query = Q()
        for word in value.split()[:4]:
            digits = "".join(ch for ch in word if ch.isdigit())
            match = (
                Q(holder__first_name__icontains=word)
                | Q(holder__last_name__icontains=word)
                | Q(holder__email__icontains=word)
            )
            if len(digits) >= 3:
                # "0712 345" and "+254712345" both find +254712345678.
                match |= Q(holder__phone_number__contains=digits.lstrip("0"))
            query &= match
        return queryset.filter(query)


def _same_gym(request: Request, **objects: Any) -> None:
    errors = {name: "Not found." for name, obj in objects.items() if obj.gym_id != request.gym.id}  # type: ignore[attr-defined]
    if errors:
        raise serializers.ValidationError(errors)


_SUBSCRIPTION_PREFETCH = (
    "periods__seats__user",
    "periods__seats__dependant",
    "dependants",
    "holder__gym_memberships",
)


@extend_schema_view(
    list=extend_schema(summary="List subscriptions", tags=["subscriptions"]),
    retrieve=extend_schema(summary="Get a subscription with its periods", tags=["subscriptions"]),
    transition=extend_schema(tags=["subscriptions"]),
)
class SubscriptionViewSet(TenantViewSet):
    """Who is on which plan, until when. Periods are added by payments.

    Front-desk staff can look memberships up (to take payments); only admins change them.
    """

    model = Subscription
    read_roles = {Role.ADMIN, Role.STAFF}
    serializer_class = SubscriptionSerializer
    filterset_class = SubscriptionFilter
    fsm_field_name = "state"
    http_method_names = ["get", "post", "head", "options"]
    ordering_fields = ["created_at", "ends_on"]

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .select_related("holder", "plan", "plan__graduates_to", "plan__replaced_by", "gym")
            .prefetch_related(*_SUBSCRIPTION_PREFETCH)
        )

    def get_serializer_class(self):
        return SubscriptionDetailSerializer if self.action != "list" else SubscriptionSerializer

    def _detail(self, sub: Subscription, code: int = status.HTTP_200_OK) -> Response:
        sub = self.get_queryset().get(pk=sub.pk)
        return Response(SubscriptionDetailSerializer(sub, context=self.get_serializer_context()).data, status=code)

    @extend_schema(
        summary="Subscribe someone to a plan",
        description=(
            "Starts in `pending_payment`; the first payment makes it `active`. Errors: 409 "
            "`already-subscribed`, `not-eligible`, `plan-retired`, `not-a-member`."
        ),
        request=SubscribeSerializer,
        responses={201: SubscriptionDetailSerializer},
        tags=["subscriptions"],
    )
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        body = SubscribeSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        _same_gym(request, member=data["member"], plan=data["plan"])
        sub = services.subscribe(
            gym=request.gym,  # type: ignore[attr-defined]
            by=request.user,
            member=data["member"],
            plan=data["plan"],
            holder_uses_seat=data["holder_uses_seat"],
        )
        return self._detail(sub, status.HTTP_201_CREATED)

    @extend_schema(
        summary="Change the plan from the next renewal",
        description="The current period and its price don't change. Errors: 409 `not-eligible`, `seats-full`.",
        request=ChangePlanSerializer,
        responses=SubscriptionDetailSerializer,
        tags=["subscriptions"],
    )
    @action(detail=True, methods=["post"], url_path="change-plan")
    def change_plan(self, request: Request, pk: str | None = None) -> Response:
        body = ChangePlanSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        _same_gym(request, plan=body.validated_data["plan"])
        sub = services.change_plan(
            self.get_object(),
            by=request.user,
            plan=body.validated_data["plan"],
            reason=body.validated_data.get("reason", ""),
        )
        return self._detail(sub)


class DependantFilter(filters.FilterSet):
    class Meta:
        model = Dependant
        fields = ["subscription", "state"]


@extend_schema_view(
    list=extend_schema(summary="List dependants", tags=["subscriptions"]),
    retrieve=extend_schema(summary="Get a dependant", tags=["subscriptions"]),
    transition=extend_schema(tags=["subscriptions"]),
)
class DependantViewSet(TenantViewSet):
    """People on a family subscription who only need door access. Changes apply from the next period."""

    model = Dependant
    serializer_class = DependantSerializer
    filterset_class = DependantFilter
    fsm_field_name = "state"
    http_method_names = ["get", "post", "head", "options"]

    @extend_schema(
        summary="Add a dependant",
        description="They get a seat from the next period. 409 `seats-full` if the plan has no seat left.",
        responses={201: DependantSerializer},
        tags=["subscriptions"],
    )
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        body = self.get_serializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = dict(body.validated_data)
        sub = data.pop("subscription")
        _same_gym(request, subscription=sub)
        dependant = services.add_dependant(sub, by=request.user, **data)
        return Response(self.get_serializer(dependant).data, status=status.HTTP_201_CREATED)


# --- The signed-in member ------------------------------------------------------------------


class NoSubscription(ProblemError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "no-subscription"
    title = "No subscription"
    default_detail = "You aren't on a plan at this gym yet. Ask at the front desk."


class MySubscriptionSerializer(SubscriptionSerializer):
    periods = serializers.SerializerMethodField()

    class Meta(SubscriptionSerializer.Meta):
        fields = [
            f for f in SubscriptionSerializer.Meta.fields if f not in {"holder", "member", "available_transitions"}
        ]
        fields += ["periods"]
        read_only_fields = fields

    @extend_schema_field(PeriodSerializer(many=True))
    def get_periods(self, sub: Subscription) -> list[dict[str, Any]]:
        """The latest 12 periods, newest first."""
        return PeriodSerializer(list(sub.periods.all())[:12], many=True).data  # type: ignore[return-value]


class MySubscriptionView(APIView):
    """The signed-in person's own subscription at the gym in X-Gym."""

    permission_classes = [IsAuthenticated, IsGymMember]

    @extend_schema(
        summary="My subscription",
        description="Your plan, days left, current period and what your next renewal costs. 404 `no-subscription`.",
        responses=MySubscriptionSerializer,
        tags=["account"],
    )
    def get(self, request: Request) -> Response:
        sub = services.subscription_of(request.user)
        if sub is None:
            raise NoSubscription()
        sub = (
            Subscription.objects.select_related("plan", "gym", "holder")
            .prefetch_related(*_SUBSCRIPTION_PREFETCH)
            .get(pk=sub.pk)
        )
        return Response(MySubscriptionSerializer(sub, context={"request": request}).data)


# --- Public ------------------------------------------------------------------------------


class PublicPlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = Plan
        fields = [
            "id",
            "name",
            "description",
            "category",
            "duration_count",
            "duration_unit",
            "price_kes",
            "max_seats",
            "eligibility",
        ]
        read_only_fields = fields


@extend_schema(
    summary="A gym's plans, for its public site",
    description="Active plans the gym shows publicly, cheapest first. No authentication.",
    responses=PublicPlanSerializer(many=True),
    tags=["public"],
    auth=[],
)
class PublicPlansView(APIView):
    permission_classes = [AllowAny]
    authentication_classes: list = []

    def get(self, request: Request, slug: str) -> Response:
        if not Gym.objects.filter(slug=slug, is_active=True).exists():
            raise Http404
        plans = Plan.all_tenants.filter(gym__slug=slug, state=PlanState.ACTIVE, is_public=True).order_by(
            "price_kes", "name"
        )
        return Response(PublicPlanSerializer(plans, many=True).data)
