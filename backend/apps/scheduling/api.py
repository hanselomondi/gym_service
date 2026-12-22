"""The schedule API: class types, classes and shifts, and the public timetable."""

from __future__ import annotations

from datetime import datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from django.db.models import QuerySet
from django.http import Http404
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api.permissions import gym_role
from apps.core.api.serializers import AvailableTransitionsField, TenantModelSerializer
from apps.core.api.viewsets import TenantViewSet
from apps.subscriptions.services import gym_today
from apps.tenancy.models import Gym, GymMembership, Role

from . import services
from .models import ClassType, ClassTypeState, ItemKind, ItemState, ScheduleItem

STAFF_ROLES: set[str] = {Role.ADMIN, Role.INSTRUCTOR, Role.STAFF}
MAX_RANGE_DAYS = 42


# --- Class types ------------------------------------------------------------------------


class ClassTypeSerializer(TenantModelSerializer):
    available_transitions = AvailableTransitionsField()

    class Meta:
        model = ClassType
        fields = ["id", "name", "description", "minutes", "state", "available_transitions", "created_at"]
        read_only_fields = ["id", "state", "available_transitions", "created_at"]
        extra_kwargs = {"minutes": {"min_value": 5, "max_value": 600}}

    def validate_name(self, value: str) -> str:
        value = " ".join(value.split())
        same = ClassType.objects.filter(name__iexact=value)
        if self.instance is not None:
            same = same.exclude(pk=self.instance.pk)
        if same.exists():
            raise serializers.ValidationError("There is already a class type with this name.")
        return value


@extend_schema_view(
    list=extend_schema(summary="List class types", description="All of the gym's class types, by name."),
    retrieve=extend_schema(summary="Get a class type"),
    create=extend_schema(summary="Add a class type", description="Admins only."),
    partial_update=extend_schema(
        summary="Change a class type",
        description="Admins only. Renaming changes every class of this type, past and future.",
    ),
    transition=extend_schema(
        summary="Retire or reinstate a class type",
        description=(
            "`retire`: no new classes of this type; ones already scheduled stay. `reinstate` "
            "undoes it. Errors: 409 `invalid-transition`."
        ),
    ),
)
class ClassTypeViewSet(TenantViewSet):
    """The kinds of class the gym runs (Strength, HIIT). The public site lists active ones."""

    model = ClassType
    serializer_class = ClassTypeSerializer
    fsm_field_name = "state"
    pagination_class = None
    http_method_names = ["get", "post", "patch", "head", "options"]
    read_roles = STAFF_ROLES
    write_roles = {Role.ADMIN}


# --- Classes and shifts -----------------------------------------------------------------


class PersonSerializer(serializers.Serializer):
    id = serializers.UUIDField(help_text="Their membership in this gym.")
    first_name = serializers.CharField(source="user.first_name")
    last_name = serializers.CharField(source="user.last_name")


class ScheduleItemSerializer(serializers.ModelSerializer):
    name = serializers.CharField(read_only=True, help_text="The class type's name, or the shift's title.")
    person = PersonSerializer(read_only=True)
    minutes = serializers.IntegerField(read_only=True)
    weekly = serializers.SerializerMethodField(help_text="Part of a weekly series.")
    available_transitions = AvailableTransitionsField()

    class Meta:
        model = ScheduleItem
        fields = [
            "id",
            "kind",
            "name",
            "class_type",
            "title",
            "person",
            "starts_at",
            "ends_at",
            "minutes",
            "weekly",
            "state",
            "available_transitions",
        ]
        read_only_fields = fields

    def get_weekly(self, obj: ScheduleItem) -> bool:
        return obj.series_id is not None


class _SlotFields(serializers.Serializer):
    class_type = serializers.PrimaryKeyRelatedField(
        queryset=ClassType.all_tenants.all(), required=False, allow_null=True, help_text="Classes only."
    )
    title = serializers.CharField(
        required=False, allow_blank=True, max_length=60, help_text='Shifts only, e.g. "Floor shift".'
    )
    person = serializers.PrimaryKeyRelatedField(
        queryset=GymMembership.all_tenants.all(),
        required=False,
        help_text="Membership id: an instructor or admin for a class; staff, an instructor or an admin for a shift.",
    )
    starts_at = serializers.DateTimeField(required=False)
    minutes = serializers.IntegerField(required=False, min_value=5, max_value=1440)

    def validate_title(self, value: str) -> str:
        return " ".join(value.split())

    def _same_gym(self, value: Any) -> Any:
        if value is not None and value.gym_id != self.context["request"].gym.id:
            raise serializers.ValidationError("Not found in this gym.")
        return value

    validate_class_type = _same_gym
    validate_person = _same_gym


class AddScheduleItemSerializer(_SlotFields):
    kind = serializers.ChoiceField(choices=ItemKind.choices)
    person = serializers.PrimaryKeyRelatedField(
        queryset=GymMembership.all_tenants.all(),
        help_text="Membership id: an instructor or admin for a class; staff, an instructor or an admin for a shift.",
    )
    starts_at = serializers.DateTimeField(help_text="From now up to 12 weeks ahead.")
    minutes = serializers.IntegerField(
        required=False, min_value=5, max_value=1440, help_text="Default for a class: its class type's length."
    )
    weekly = serializers.BooleanField(default=False, help_text="Repeat every week at this day and time.")

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs["kind"] == ItemKind.CLASS:
            if not attrs.get("class_type"):
                raise serializers.ValidationError({"class_type": "Choose a class type."})
            attrs.setdefault("minutes", attrs["class_type"].minutes)
            attrs["title"] = ""
        else:
            if not attrs.get("title"):
                raise serializers.ValidationError({"title": "Give the shift a name, e.g. Floor shift."})
            if "minutes" not in attrs:
                raise serializers.ValidationError({"minutes": "How long is the shift?"})
            attrs["class_type"] = None
        return attrs


class ChangeScheduleItemSerializer(_SlotFields):
    scope = serializers.ChoiceField(
        choices=[("this", "Just this one"), ("following", "This one and every week after")],
        help_text="`following` only for weekly items.",
    )


class ScheduleRangeSerializer(serializers.Serializer):
    start = serializers.DateField(help_text="First day, gym time.")
    end = serializers.DateField(help_text=f"Last day, inclusive. At most {MAX_RANGE_DAYS} days after `start`.")
    person = serializers.UUIDField(required=False, help_text="Only this membership's classes and shifts.")
    kind = serializers.ChoiceField(choices=ItemKind.choices, required=False)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        days = (attrs["end"] - attrs["start"]).days
        if days < 0 or days >= MAX_RANGE_DAYS:
            raise serializers.ValidationError({"end": f"Between `start` and {MAX_RANGE_DAYS} days after it."})
        return attrs


def _day_bounds(gym: Gym, first: Any, last: Any) -> tuple[datetime, datetime]:
    tz = ZoneInfo(gym.timezone)
    return datetime.combine(first, time(), tzinfo=tz), datetime.combine(last + timedelta(days=1), time(), tzinfo=tz)


@extend_schema_view(
    list=extend_schema(
        summary="List classes and shifts",
        description=(
            "Everything scheduled between two days (gym time), cancelled ones included, by start "
            "time. Admins see the whole gym; instructors and staff see only their own."
        ),
        parameters=[ScheduleRangeSerializer],
    ),
    retrieve=extend_schema(summary="Get a class or shift"),
    create=extend_schema(
        summary="Add a class or shift",
        description=(
            "Admins only. Once, or every week (`weekly`). Nobody can have two classes, or two "
            "shifts, at the same time; a class during the same person's shift is fine. Errors: "
            "400 `outside-schedule-window`, `cannot-be-booked`, `class-type-retired`; 409 "
            "`schedule-clash`."
        ),
        request=AddScheduleItemSerializer,
        responses={201: ScheduleItemSerializer},
    ),
    partial_update=extend_schema(
        summary="Change a class or shift",
        description=(
            "Admins only. `scope: this` changes just this one; `following` changes it and every "
            "week after (the weekly series is split here). Past ones don't change. Errors as for "
            "adding, plus 409 `schedule-item-started` and `not-repeating`."
        ),
        request=ChangeScheduleItemSerializer,
    ),
    transition=extend_schema(
        summary="Cancel or reinstate one class or shift",
        description=(
            "`cancel` this day only (it stays on the schedule, marked cancelled); `reinstate` "
            "undoes it. Only before it starts. Errors: 409 `invalid-transition`, `schedule-clash`."
        ),
    ),
)
class ScheduleItemViewSet(TenantViewSet):
    """The gym's classes and staff shifts."""

    model = ScheduleItem
    serializer_class = ScheduleItemSerializer
    fsm_field_name = "state"
    pagination_class = None
    http_method_names = ["get", "post", "patch", "head", "options"]
    read_roles = STAFF_ROLES
    write_roles = {Role.ADMIN}

    def get_queryset(self) -> QuerySet:
        queryset = super().get_queryset().select_related("class_type", "person__user")
        if getattr(self, "swagger_fake_view", False):
            return queryset
        request = self.request
        if gym_role(request) != Role.ADMIN and not getattr(request.user, "is_platform_admin", False):
            queryset = queryset.filter(person__user=request.user)
        return queryset

    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        query = ScheduleRangeSerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        first, last = _day_bounds(request.gym, query.validated_data["start"], query.validated_data["end"])  # type: ignore[attr-defined]
        items = self.filter_queryset(self.get_queryset()).filter(starts_at__gte=first, starts_at__lt=last)
        if "person" in query.validated_data:
            items = items.filter(person_id=query.validated_data["person"])
        if "kind" in query.validated_data:
            items = items.filter(kind=query.validated_data["kind"])
        return Response(self.get_serializer(items.order_by("starts_at"), many=True).data)

    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        body = AddScheduleItemSerializer(data=request.data, context=self.get_serializer_context())
        body.is_valid(raise_exception=True)
        data = body.validated_data
        slot = services.Slot(data["kind"], data["person"], data["minutes"], data["class_type"], data.get("title", ""))
        item = services.add(request.gym, slot, starts_at=data["starts_at"], weekly=data["weekly"])  # type: ignore[attr-defined]
        return Response(self.get_serializer(item).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        item = self.get_object()
        body = ChangeScheduleItemSerializer(data=request.data, context=self.get_serializer_context())
        body.is_valid(raise_exception=True)
        changes = dict(body.validated_data)
        scope = changes.pop("scope")
        if item.kind == ItemKind.CLASS:
            changes.pop("title", None)
            if "class_type" in changes and changes["class_type"] is None:
                raise serializers.ValidationError({"class_type": "A class needs a class type."})
        else:
            changes.pop("class_type", None)
            if "title" in changes and not changes["title"]:
                raise serializers.ValidationError({"title": "Give the shift a name."})
        item = services.change(item, scope=scope, **changes)
        return Response(self.get_serializer(item).data)

    def perform_transition(
        self, obj: ScheduleItem, transition: str, *, by: Any, reason: str, data: dict[str, Any]
    ) -> ScheduleItem:
        # Its only transitions; both tell the people affected.
        if transition == "reinstate":
            return services.reinstate(obj, by=by, reason=reason)
        return services.cancel(obj, by=by, reason=reason)

    @extend_schema(
        summary="Stop a weekly class or shift",
        description=(
            "Admins only. Removes it from this day on; earlier ones stay. Errors: 409 "
            "`not-repeating`, `schedule-item-started`."
        ),
        request=None,
        responses={204: None},
    )
    @action(detail=True, methods=["post"], url_path="stop-repeating")
    def stop_repeating(self, request: Request, pk: str | None = None) -> Response:
        services.stop_repeating(self.get_object())
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- Public -----------------------------------------------------------------------------


class PublicClassTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = ClassType
        fields = ["id", "name", "description", "minutes"]
        read_only_fields = fields


class PublicClassSerializer(serializers.ModelSerializer):
    name = serializers.CharField(read_only=True)
    class_type = serializers.UUIDField(source="class_type_id", read_only=True)
    instructor = serializers.CharField(source="person.user.first_name", read_only=True)
    minutes = serializers.IntegerField(read_only=True)

    class Meta:
        model = ScheduleItem
        fields = ["id", "name", "class_type", "instructor", "starts_at", "minutes", "state"]
        read_only_fields = fields


class PublicTimetableSerializer(serializers.Serializer):
    start = serializers.DateField()
    end = serializers.DateField()
    class_types = PublicClassTypeSerializer(many=True, help_text="Active class types, by name.")
    classes = PublicClassSerializer(many=True, help_text="Classes in the week, cancelled ones included.")


@extend_schema(
    summary="A gym's timetable, for its public site",
    description=(
        "A week of classes from `start` (default: today, gym time) and the gym's class types. "
        "Shifts are never shown. No authentication."
    ),
    parameters=[OpenApiParameter("start", str, description="First day, YYYY-MM-DD.")],
    responses=PublicTimetableSerializer,
    tags=["public"],
    auth=[],
)
class PublicTimetableView(APIView):
    permission_classes = [AllowAny]
    authentication_classes: list = []

    def get(self, request: Request, slug: str) -> Response:
        gym = Gym.objects.filter(slug=slug, is_active=True).first()
        if gym is None:
            raise Http404
        start = serializers.DateField().run_validation(request.query_params.get("start") or gym_today(gym))
        end = start + timedelta(days=6)
        first, last = _day_bounds(gym, start, end)
        classes = (
            ScheduleItem.all_tenants.filter(gym=gym, kind=ItemKind.CLASS, starts_at__gte=first, starts_at__lt=last)
            .filter(state__in=[ItemState.SCHEDULED, ItemState.CANCELLED])
            .select_related("class_type", "person__user")
            .order_by("starts_at")
        )
        types = ClassType.all_tenants.filter(gym=gym, state=ClassTypeState.ACTIVE).order_by("name")
        body = {"start": start, "end": end, "class_types": types, "classes": classes}
        return Response(PublicTimetableSerializer(body).data)
