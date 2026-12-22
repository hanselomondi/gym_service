"""The inventory API: equipment and its repairs, and stock with its movements.

Everyone on the team (admins, front desk, instructors) can see inventory, report equipment
broken and record stock received, used or counted. Adding and editing things, putting
equipment back in service, retiring it, and anything that records a cost, are for admins.
"""

from __future__ import annotations

from typing import Any

from django.db.models import F, QuerySet, Sum
from drf_spectacular.utils import extend_schema, extend_schema_field, extend_schema_view
from rest_framework import exceptions, serializers, status
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response

from apps.core.api.errors import ProblemError
from apps.core.api.permissions import gym_role
from apps.core.api.serializers import AvailableTransitionsField, TransitionRequestSerializer
from apps.core.api.viewsets import TenantViewSet
from apps.expenses.models import Expense, ExpenseCategory, ExpenseMethod
from apps.subscriptions.services import gym_today
from apps.tenancy.models import Role

from . import services
from .models import Equipment, EquipmentState, Repair, StockItem, StockMovement

TEAM: set[str] = {Role.ADMIN, Role.STAFF, Role.INSTRUCTOR}


class CostsNeedAdmin(ProblemError):
    status_code = status.HTTP_403_FORBIDDEN
    code = "costs-need-admin"
    title = "Only admins record costs"
    default_detail = "Leave the cost out, and ask an admin to record it as an expense."


def _is_admin(request: Request) -> bool:
    return getattr(request.user, "is_platform_admin", False) or gym_role(request) == Role.ADMIN


def _require_admin(request: Request) -> None:
    if not _is_admin(request):
        raise exceptions.PermissionDenied("Only admins can do this.")


def _name(user: Any) -> str:
    if user is None:
        return ""
    return f"{user.first_name} {user.last_name}".strip() or user.username


class PaidWithMixin(serializers.Serializer):
    paid_with = serializers.ChoiceField(
        choices=ExpenseMethod.choices,
        required=False,
        allow_blank=True,
        help_text="How it was paid. With a cost, the cost is recorded as an expense.",
    )


# --- Equipment -----------------------------------------------------------------------------


class RepairSerializer(serializers.ModelSerializer):
    opened_by_name = serializers.SerializerMethodField()

    class Meta:
        model = Repair
        fields = ["id", "problem", "opened_by_name", "created_at", "closed_at", "cost_kes"]
        read_only_fields = fields

    def get_opened_by_name(self, repair: Repair) -> str:
        return _name(repair.opened_by)


class EquipmentSerializer(serializers.ModelSerializer):
    open_repair = serializers.SerializerMethodField(help_text="The open repair while it's under maintenance.")
    available_transitions = AvailableTransitionsField()

    class Meta:
        model = Equipment
        fields = [
            "id",
            "name",
            "area",
            "serial",
            "notes",
            "purchased_on",
            "purchase_price_kes",
            "state",
            "open_repair",
            "available_transitions",
            "created_at",
        ]
        read_only_fields = ["id", "state", "open_repair", "available_transitions", "created_at"]

    @extend_schema_field(RepairSerializer(allow_null=True))
    def get_open_repair(self, equipment: Equipment) -> dict | None:
        repair = next((r for r in equipment.repairs.all() if r.closed_at is None), None)
        return RepairSerializer(repair).data if repair else None


class EquipmentWriteSerializer(PaidWithMixin, serializers.ModelSerializer):
    class Meta:
        model = Equipment
        fields = ["name", "area", "serial", "notes", "purchased_on", "purchase_price_kes", "paid_with"]


class EquipmentTransitionSerializer(TransitionRequestSerializer):
    """`reason` is the problem for `report_fault`. A repair cost goes with `return_to_service`."""

    repair_cost_kes = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    paid_with = serializers.ChoiceField(choices=ExpenseMethod.choices, required=False, allow_blank=True)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs.get("repair_cost_kes") and not attrs.get("paid_with"):
            raise serializers.ValidationError({"paid_with": "Say how the repair was paid."})
        return attrs


class EquipmentSummarySerializer(serializers.Serializer):
    in_service = serializers.IntegerField()
    under_maintenance = serializers.IntegerField()
    retired = serializers.IntegerField()
    stock_to_reorder = serializers.IntegerField(help_text="Stocked items below their reorder level.")
    repairs_this_month_kes = serializers.IntegerField(
        allow_null=True, help_text="What repairs cost this month, in the gym's time. Admins only; null for others."
    )


@extend_schema_view(
    transition=extend_schema(
        request=EquipmentTransitionSerializer,
        description=(
            "Runs the named transition; valid names are in `available_transitions`. "
            "`report_fault` (anyone on the team) needs `reason`: what's wrong. "
            "`return_to_service` (admins) takes an optional `repair_cost_kes` with `paid_with`, "
            "recorded as a Repairs expense. `retire` (admins) is final. "
            "Errors: 400 `problem-required`; 409 `invalid-transition`."
        ),
    )
)
class EquipmentViewSet(TenantViewSet):
    """Machines and sets: what's in service, what's being fixed, and what's retired."""

    model = Equipment
    serializer_class = EquipmentSerializer
    fsm_field_name = "state"
    transition_request_serializer = EquipmentTransitionSerializer
    pagination_class = None
    http_method_names = ["get", "post", "patch", "head", "options"]
    read_roles = TEAM
    write_roles = TEAM
    filterset_fields = ["state", "area"]

    def get_queryset(self) -> QuerySet:
        return super().get_queryset().prefetch_related("repairs__opened_by")

    @extend_schema(request=EquipmentWriteSerializer, responses={201: EquipmentSerializer})
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        _require_admin(request)
        body = EquipmentWriteSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = dict(body.validated_data)
        equipment = services.add_equipment(
            request.gym,  # type: ignore[attr-defined]
            by=request.user,
            paid_with=data.pop("paid_with", ""),
            **data,
        )
        return Response(self.get_serializer(self.get_queryset().get(pk=equipment.pk)).data, status=201)

    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        _require_admin(request)
        return super().partial_update(request, *args, **kwargs)

    def perform_transition(self, obj: Any, transition: str, *, by: Any, reason: str, data: dict[str, Any]) -> Any:
        if transition == "report_fault":
            services.report_fault(obj, by=by, problem=reason)
        elif transition == "return_to_service":
            services.return_to_service(
                obj, by=by, cost_kes=data.get("repair_cost_kes"), paid_with=data.get("paid_with", ""), note=reason
            )
        else:
            services.retire(obj, by=by, reason=reason)
        return self.get_queryset().get(pk=obj.pk)

    @extend_schema(summary="Inventory at a glance", responses=EquipmentSummarySerializer)
    @action(detail=False, methods=["get"])
    def summary(self, request: Request) -> Response:
        counts = {state: 0 for state in EquipmentState.values}
        for state in Equipment.objects.values_list("state", flat=True):
            counts[state] += 1
        repairs = None
        if _is_admin(request):
            month = gym_today(request.gym).replace(day=1)  # type: ignore[attr-defined]
            spent = Expense.objects.filter(category=ExpenseCategory.REPAIRS, spent_on__gte=month)
            repairs = spent.aggregate(total=Sum("amount_kes"))["total"] or 0
        return Response(
            EquipmentSummarySerializer(
                {
                    **counts,
                    "stock_to_reorder": StockItem.objects.filter(
                        is_active=True, on_hand__lt=F("reorder_level")
                    ).count(),
                    "repairs_this_month_kes": repairs,
                }
            ).data
        )


# --- Stock ---------------------------------------------------------------------------------


class StockItemSerializer(serializers.ModelSerializer):
    needs_reorder = serializers.BooleanField(read_only=True)

    class Meta:
        model = StockItem
        fields = ["id", "name", "unit", "on_hand", "reorder_level", "is_active", "needs_reorder", "updated_at"]
        read_only_fields = ["id", "on_hand", "needs_reorder", "updated_at"]

    def validate_name(self, value: str) -> str:
        value = value.strip()
        same = StockItem.objects.filter(name__iexact=value)
        if self.instance is not None:
            same = same.exclude(pk=self.instance.pk)
        if same.exists():
            raise serializers.ValidationError("There's already an item with this name.")
        return value


class StockItemCreateSerializer(StockItemSerializer):
    on_hand = serializers.IntegerField(min_value=0, default=0, help_text="How many there are now.")

    class Meta(StockItemSerializer.Meta):
        read_only_fields = ["id", "needs_reorder", "updated_at"]


class ReceivedSerializer(PaidWithMixin):
    quantity = serializers.IntegerField(min_value=1)
    cost_kes = serializers.IntegerField(
        required=False, allow_null=True, min_value=1, help_text="What it cost in all. Admins only."
    )
    note = serializers.CharField(required=False, allow_blank=True, max_length=200)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs.get("cost_kes") and not attrs.get("paid_with"):
            raise serializers.ValidationError({"paid_with": "Say how it was paid."})
        return attrs


class UsedSerializer(serializers.Serializer):
    quantity = serializers.IntegerField(min_value=1)
    note = serializers.CharField(required=False, allow_blank=True, max_length=200)


class CountedSerializer(serializers.Serializer):
    on_hand = serializers.IntegerField(min_value=0, help_text="How many are really there.")
    note = serializers.CharField(required=False, allow_blank=True, max_length=200)


class StockMovementSerializer(serializers.ModelSerializer):
    by_name = serializers.SerializerMethodField()

    class Meta:
        model = StockMovement
        fields = ["id", "kind", "change", "on_hand_after", "cost_kes", "note", "by_name", "created_at"]
        read_only_fields = fields

    def get_by_name(self, movement: StockMovement) -> str:
        return _name(movement.by)


class StockItemViewSet(TenantViewSet):
    """Things the gym counts and reorders, and every change to how many are on hand."""

    model = StockItem
    serializer_class = StockItemSerializer
    pagination_class = None
    http_method_names = ["get", "post", "patch", "head", "options"]
    read_roles = TEAM
    write_roles = TEAM
    filterset_fields = ["is_active"]

    @extend_schema(request=StockItemCreateSerializer, responses={201: StockItemSerializer})
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        _require_admin(request)
        body = StockItemCreateSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        item = services.add_stock_item(request.gym, by=request.user, **body.validated_data)  # type: ignore[attr-defined]
        return Response(self.get_serializer(item).data, status=201)

    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        _require_admin(request)
        return super().partial_update(request, *args, **kwargs)

    def _done(self, item: StockItem) -> Response:
        item.refresh_from_db()
        return Response(self.get_serializer(item).data)

    @extend_schema(summary="Stock arrived", request=ReceivedSerializer, responses=StockItemSerializer)
    @action(detail=True, methods=["post"])
    def received(self, request: Request, pk: str | None = None) -> Response:
        body = ReceivedSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        if data.get("cost_kes") and not _is_admin(request):
            raise CostsNeedAdmin()
        item = self.get_object()
        services.receive(
            item,
            by=request.user,
            quantity=data["quantity"],
            cost_kes=data.get("cost_kes"),
            paid_with=data.get("paid_with", ""),
            note=data.get("note", ""),
        )
        return self._done(item)

    @extend_schema(
        summary="Stock used",
        description="409 `not-enough-stock` when it's more than is on hand.",
        request=UsedSerializer,
        responses=StockItemSerializer,
    )
    @action(detail=True, methods=["post"])
    def used(self, request: Request, pk: str | None = None) -> Response:
        body = UsedSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        item = self.get_object()
        services.use(item, by=request.user, **body.validated_data)
        return self._done(item)

    @extend_schema(summary="Stock counted", request=CountedSerializer, responses=StockItemSerializer)
    @action(detail=True, methods=["post"])
    def counted(self, request: Request, pk: str | None = None) -> Response:
        body = CountedSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        item = self.get_object()
        services.count(item, by=request.user, **body.validated_data)
        return self._done(item)

    @extend_schema(
        summary="Stock history", description="The latest 50 changes.", responses=StockMovementSerializer(many=True)
    )
    @action(detail=True, methods=["get"])
    def movements(self, request: Request, pk: str | None = None) -> Response:
        item = self.get_object()
        rows = StockMovement.objects.filter(item=item).select_related("by")[:50]
        return Response(StockMovementSerializer(rows, many=True).data)
