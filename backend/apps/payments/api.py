"""Payments API: quotes, cash and M-Pesa codes at the front desk, M-Pesa prompts, voiding,
the member's own payments, and Safaricom's callback."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, cast

from django.db.models import Count, Q, Sum
from django.http import Http404
from django.utils import timezone
from django_filters import rest_framework as filters
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema, extend_schema_view, inline_serializer
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.phone import InvalidPhoneNumber, normalise_phone
from apps.core.api.errors import ProblemError
from apps.core.api.permissions import IsGymMember
from apps.core.api.serializers import AvailableTransitionsField
from apps.core.api.viewsets import TenantViewSet
from apps.subscriptions.api import PlanSummarySerializer
from apps.subscriptions.models import Plan, Subscription
from apps.subscriptions.services import gym_today, subscription_of
from apps.tenancy.models import Gym, Role

from . import services
from .models import (
    MAX_PERIODS_PER_PAYMENT,
    MONEY_IN_STATES,
    MpesaAccount,
    Payment,
    PaymentMethod,
    PaymentPurpose,
    PaymentState,
    mpesa_receipt_validator,
)

# --- Serializers ----------------------------------------------------------------------------


class PaymentSerializer(serializers.ModelSerializer):
    # Membership payments only, so these are always set.
    subscription = serializers.UUIDField(source="subscription_id", read_only=True)
    plan = PlanSummarySerializer(read_only=True)
    holder_name = serializers.SerializerMethodField()
    member = serializers.SerializerMethodField(help_text="The payer's membership id (from People).")
    recorded_by_name = serializers.SerializerMethodField()
    covers_from = serializers.SerializerMethodField(help_text="First day of the periods it paid for.")
    covers_to = serializers.SerializerMethodField(help_text="Last day of the periods it paid for.")
    available_transitions = AvailableTransitionsField()

    class Meta:
        model = Payment
        fields = [
            "id",
            "reference",
            "subscription",
            "member",
            "holder_name",
            "plan",
            "period_count",
            "price_kes",
            "amount_kes",
            "method",
            "state",
            "phone_number",
            "mpesa_receipt",
            "failure_reason",
            "recorded_by_name",
            "paid_at",
            "covers_from",
            "covers_to",
            "available_transitions",
            "created_at",
        ]
        read_only_fields = fields

    def _holder(self, payment: Payment) -> Any:
        return cast("Subscription", payment.subscription).holder  # membership payments only

    def get_holder_name(self, payment: Payment) -> str:
        holder = self._holder(payment)
        return holder.get_full_name() or holder.username

    def get_member(self, payment: Payment) -> str | None:
        holder = self._holder(payment)
        member = next((m for m in holder.gym_memberships.all() if m.gym_id == payment.gym_id), None)
        return str(member.pk) if member else None

    def get_recorded_by_name(self, payment: Payment) -> str | None:
        user = payment.recorded_by
        return (user.get_full_name() or user.username) if user else None

    def _periods(self, payment: Payment) -> list[Any]:
        return sorted(payment.periods.all(), key=lambda p: p.starts_on)

    def get_covers_from(self, payment: Payment) -> date | None:
        periods = self._periods(payment)
        return periods[0].starts_on if periods else None

    def get_covers_to(self, payment: Payment) -> date | None:
        periods = self._periods(payment)
        return periods[-1].ends_on if periods else None


class MyPaymentSerializer(PaymentSerializer):
    class Meta(PaymentSerializer.Meta):
        fields = [
            f for f in PaymentSerializer.Meta.fields if f not in {"available_transitions", "holder_name", "member"}
        ]
        read_only_fields = fields


class PlanOptionSerializer(serializers.Serializer):
    plan = PlanSummarySerializer()
    available = serializers.BooleanField()
    reason = serializers.CharField(help_text="Why it can't be chosen now; empty when it can.")


class QuoteDetailSerializer(serializers.Serializer):
    plan = PlanSummarySerializer()
    period_count = serializers.IntegerField()
    price_kes = serializers.IntegerField()
    amount_kes = serializers.IntegerField(help_text="price_kes times period_count. Cash and codes must echo it.")
    starts_on = serializers.DateField()
    ends_on = serializers.DateField()


class QuoteSerializer(serializers.Serializer):
    quote = QuoteDetailSerializer(allow_null=True, help_text="Null when this choice can't be paid for.")
    problem = serializers.CharField(allow_blank=True, help_text="Why not, in words a person can act on.")
    default_plan = serializers.UUIDField(help_text="The plan renewing would normally use.")
    options = PlanOptionSerializer(many=True)
    max_periods = serializers.IntegerField()
    mpesa_enabled = serializers.BooleanField(help_text="Whether M-Pesa prompts can be sent at this gym.")


class QuoteRequestSerializer(serializers.Serializer):
    plan = serializers.PrimaryKeyRelatedField(
        queryset=Plan.all_tenants.all(), required=False, allow_null=True, help_text="Default: the renewal plan."
    )
    period_count = serializers.IntegerField(min_value=1, max_value=MAX_PERIODS_PER_PAYMENT, default=1)


class DeskQuoteRequestSerializer(QuoteRequestSerializer):
    subscription = serializers.PrimaryKeyRelatedField(queryset=Subscription.all_tenants.all())


class RecordPaymentSerializer(DeskQuoteRequestSerializer):
    method = serializers.ChoiceField(choices=[PaymentMethod.CASH, PaymentMethod.MPESA_CODE])
    amount_kes = serializers.IntegerField(
        min_value=1, help_text="The quoted amount, confirming exactly this was received. 409 `amount-changed` if not."
    )
    mpesa_receipt = serializers.CharField(required=False, allow_blank=True, max_length=20)
    phone_number = serializers.CharField(required=False, allow_blank=True, max_length=32)

    def validate_mpesa_receipt(self, value: str) -> str:
        value = value.strip().upper()
        if value:
            mpesa_receipt_validator(value)
        return value

    def validate_phone_number(self, value: str) -> str:
        return _phone(value) if value.strip() else ""

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs["method"] == PaymentMethod.MPESA_CODE and not attrs.get("mpesa_receipt"):
            raise serializers.ValidationError({"mpesa_receipt": "Enter the M-Pesa code from the payment message."})
        if attrs["method"] == PaymentMethod.CASH:
            attrs["mpesa_receipt"] = ""
        return attrs


class PromptRequestSerializer(QuoteRequestSerializer):
    phone_number = serializers.CharField(max_length=32, help_text="The phone to prompt, e.g. 0712 345 678.")

    def validate_phone_number(self, value: str) -> str:
        return _phone(value)


class DeskPromptRequestSerializer(PromptRequestSerializer):
    subscription = serializers.PrimaryKeyRelatedField(queryset=Subscription.all_tenants.all())


class MyPromptRequestSerializer(PromptRequestSerializer):
    phone_number = serializers.CharField(
        max_length=32, required=False, help_text="Default: the phone number on your account."
    )


def _phone(value: str) -> str:
    try:
        return normalise_phone(value)
    except InvalidPhoneNumber as exc:
        raise serializers.ValidationError(str(exc)) from exc


def _check_gym(gym: Gym, **objects: Any) -> None:
    errors = {name: "Not found." for name, obj in objects.items() if obj is not None and obj.gym_id != gym.id}
    if errors:
        raise serializers.ValidationError(errors)


def _quote_response(sub: Subscription, *, plan: Plan | None, period_count: int, include_private: bool) -> dict:
    today = gym_today(sub.gym)
    options = services.payable_plans(sub, include_private=include_private, today=today)
    default = services.default_plan(sub, today)
    chosen = plan or default
    if not include_private and not any(o.plan.pk == chosen.pk for o in options):
        raise serializers.ValidationError({"plan": "Not found."})
    quote, problem = None, ""
    try:
        quote = services.quote(sub, plan=chosen, period_count=period_count, today=today)
    except ProblemError as exc:
        problem = str(exc.detail)
    return {
        "quote": quote.__dict__ if quote else None,
        "problem": problem,
        "default_plan": default.pk,
        "options": [o.__dict__ for o in options],
        "max_periods": MAX_PERIODS_PER_PAYMENT,
        "mpesa_enabled": MpesaAccount.objects.filter(is_enabled=True).exists(),
    }


_PAYMENT_RELATED = ("plan", "subscription__holder", "recorded_by")


def _with_related(qs: Any) -> Any:
    return qs.select_related(*_PAYMENT_RELATED).prefetch_related("periods", "subscription__holder__gym_memberships")


# --- Front desk and admin ---------------------------------------------------------------------


class PaymentFilter(filters.FilterSet):
    member = filters.UUIDFilter(method="filter_member", help_text="A person's membership id (from People).")
    paid_on = filters.DateFilter(method="filter_paid_on", help_text="Paid on this day, gym time.")

    class Meta:
        model = Payment
        fields = ["subscription", "method", "state"]

    def filter_member(self, queryset, name, value):
        return queryset.filter(subscription__holder__gym_memberships__id=value)

    def filter_paid_on(self, queryset, name, value):
        return queryset.filter(paid_at__date=value)


class DaySummarySerializer(serializers.Serializer):
    day = serializers.DateField()
    total_kes = serializers.IntegerField()
    count = serializers.IntegerField()
    by_method = serializers.DictField(child=serializers.IntegerField(), help_text="KES per method.")


@extend_schema_view(
    list=extend_schema(summary="List payments", tags=["payments"]),
    retrieve=extend_schema(summary="Get a payment", tags=["payments"]),
    transition=extend_schema(
        tags=["payments"],
        description=(
            "`void` (admins, with a reason): undo the latest paid payment of a membership. The "
            "periods it bought are removed and the paid-until date moves back. M-Pesa money "
            "isn't returned by this; refund it in M-Pesa. 409 `invalid-transition` if it isn't "
            "the latest, 400 `reason-required`."
        ),
    ),
)
class PaymentViewSet(TenantViewSet):
    """Money in. Admins and front-desk staff record and look up payments; admins void them."""

    model = Payment
    serializer_class = PaymentSerializer
    filterset_class = PaymentFilter
    fsm_field_name = "state"
    read_roles = {Role.ADMIN, Role.STAFF}
    write_roles = {Role.ADMIN, Role.STAFF}
    http_method_names = ["get", "post", "head", "options"]
    ordering_fields = ["created_at", "paid_at", "amount_kes"]

    def get_queryset(self):
        # Event payments belong to their event (see /events/{id}/registrations/).
        return _with_related(super().get_queryset().filter(purpose=PaymentPurpose.MEMBERSHIP))

    def perform_transition(
        self, obj: Payment, transition: str, *, by: Any, reason: str, data: dict[str, Any]
    ) -> Payment:
        if transition == "void":
            services.void_payment(obj, by=by, reason=reason)
            return self.get_queryset().get(pk=obj.pk)
        return super().perform_transition(obj, transition, by=by, reason=reason, data=data)

    def _detail(self, payment: Payment, code: int = status.HTTP_200_OK) -> Response:
        payment = self.get_queryset().get(pk=payment.pk)
        return Response(PaymentSerializer(payment, context=self.get_serializer_context()).data, status=code)

    @extend_schema(
        summary="Record cash or an M-Pesa code",
        description=(
            "For money already received at the front desk. Send the `amount_kes` from the quote "
            "to confirm exactly that was received; the payment is `paid` at once and adds its "
            "periods. Errors: 409 `amount-changed`, `duplicate-mpesa-code`, `not-eligible`, "
            "`plan-retired`, `seats-full`, `proof-runs-out`, `subscription-closed`."
        ),
        request=RecordPaymentSerializer,
        responses={201: PaymentSerializer},
    )
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        body = RecordPaymentSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        _check_gym(request.gym, subscription=data["subscription"], plan=data.get("plan"))  # type: ignore[attr-defined]
        payment = services.record_payment(
            data["subscription"],
            by=request.user,
            method=data["method"],
            plan=data.get("plan"),
            period_count=data["period_count"],
            amount_kes=data["amount_kes"],
            mpesa_receipt=data.get("mpesa_receipt", ""),
            phone_number=data.get("phone_number", ""),
        )
        return self._detail(payment, status.HTTP_201_CREATED)

    @extend_schema(
        summary="Price a payment",
        description=(
            "What paying for `period_count` periods of `plan` costs and which dates it covers, "
            "with the plans that can be chosen. Business rules that block a choice come back "
            "in `problem`, not as an error."
        ),
        request=DeskQuoteRequestSerializer,
        responses=QuoteSerializer,
    )
    @action(detail=False, methods=["post"])
    def quote(self, request: Request) -> Response:
        body = DeskQuoteRequestSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        _check_gym(request.gym, subscription=data["subscription"], plan=data.get("plan"))  # type: ignore[attr-defined]
        payload = _quote_response(
            data["subscription"], plan=data.get("plan"), period_count=data["period_count"], include_private=True
        )
        return Response(QuoteSerializer(payload).data)

    @extend_schema(
        summary="Send an M-Pesa prompt",
        description=(
            "Asks the phone to approve paying the quoted amount. Returns the payment `pending`; "
            "poll `check` until it is `paid` or `failed`. Errors: 409 `mpesa-not-set-up`, "
            "`payment-in-progress`; 400 `amount-too-large`; 502 `mpesa-unavailable`."
        ),
        request=DeskPromptRequestSerializer,
        responses={202: PaymentSerializer},
    )
    @action(detail=False, methods=["post"], url_path="mpesa-prompt")
    def mpesa_prompt(self, request: Request) -> Response:
        body = DeskPromptRequestSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        _check_gym(request.gym, subscription=data["subscription"], plan=data.get("plan"))  # type: ignore[attr-defined]
        payment = services.request_prompt(
            data["subscription"],
            by=request.user,
            plan=data.get("plan"),
            period_count=data["period_count"],
            phone_number=data["phone_number"],
        )
        return self._detail(payment, status.HTTP_202_ACCEPTED)

    @extend_schema(
        summary="Check an M-Pesa prompt",
        description="Asks M-Pesa about a pending prompt (at most every few seconds) and returns the payment.",
        request=None,
        responses=PaymentSerializer,
    )
    @action(detail=True, methods=["post"])
    def check(self, request: Request, pk: str | None = None) -> Response:
        payment = services.check_payment(self.get_object())
        return self._detail(payment)

    @extend_schema(
        summary="Money taken on a day",
        description=(
            "Money taken on `day` (default today, gym time), for cashing up: membership and "
            "event payments, refunds still to send included."
        ),
        parameters=[],
        responses=DaySummarySerializer,
    )
    @action(detail=False, methods=["get"])
    def summary(self, request: Request) -> Response:
        gym: Gym = request.gym  # type: ignore[attr-defined]
        raw = request.query_params.get("day")
        try:
            day = date.fromisoformat(raw) if raw else gym_today(gym)
        except ValueError as exc:
            raise serializers.ValidationError({"day": "Use YYYY-MM-DD."}) from exc
        paid = Payment.objects.filter(state__in=MONEY_IN_STATES, paid_at__date=day)
        rows = paid.values("method").annotate(total=Sum("amount_kes"), n=Count("id"))
        by_method = {m: 0 for m in PaymentMethod.values}
        for row in rows:
            by_method[row["method"]] = row["total"] or 0
        totals = paid.aggregate(total=Sum("amount_kes"), n=Count("id"))
        return Response(
            DaySummarySerializer(
                {"day": day, "total_kes": totals["total"] or 0, "count": totals["n"], "by_method": by_method}
            ).data
        )


# --- The member's own payments -----------------------------------------------------------------


class NoSubscriptionToPay(ProblemError):
    status_code = 404
    code = "no-subscription"
    title = "Not on a plan"
    default_detail = "You're not on a plan at this gym yet. Ask at the front desk."


def _own_subscription(request: Request) -> Subscription:
    sub = subscription_of(request.user)
    if sub is None:
        raise NoSubscriptionToPay()
    return Subscription.objects.select_related("holder", "gym", "plan").get(pk=sub.pk)


class MyPaymentsView(APIView):
    permission_classes = [IsAuthenticated, IsGymMember]

    @extend_schema(
        summary="My payments",
        description="Your latest payments at the gym in X-Gym, newest first.",
        responses=MyPaymentSerializer(many=True),
        tags=["account"],
    )
    def get(self, request: Request) -> Response:
        payments = _with_related(
            Payment.objects.filter(subscription__holder=request.user).exclude(
                Q(state=PaymentState.FAILED) & Q(created_at__lt=timezone.now() - timedelta(days=7))
            )
        )[:24]
        return Response(MyPaymentSerializer(payments, many=True).data)


class MyPaymentQuoteView(APIView):
    permission_classes = [IsAuthenticated, IsGymMember]

    @extend_schema(
        summary="Price my renewal",
        description="Like the front-desk quote, for your own membership and the gym's public plans.",
        request=QuoteRequestSerializer,
        responses=QuoteSerializer,
        tags=["account"],
    )
    def post(self, request: Request) -> Response:
        body = QuoteRequestSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        sub = _own_subscription(request)
        _check_gym(request.gym, plan=data.get("plan"))  # type: ignore[attr-defined]
        payload = _quote_response(sub, plan=data.get("plan"), period_count=data["period_count"], include_private=False)
        return Response(QuoteSerializer(payload).data)


class MyPaymentPromptView(APIView):
    permission_classes = [IsAuthenticated, IsGymMember]

    @extend_schema(
        summary="Pay with M-Pesa",
        description=(
            "Sends an M-Pesa prompt to your phone (or `phone_number`) for the quoted amount. "
            "Poll `my/payments/{id}/check/` until it is `paid` or `failed`."
        ),
        request=MyPromptRequestSerializer,
        responses={202: MyPaymentSerializer},
        tags=["account"],
    )
    def post(self, request: Request) -> Response:
        body = MyPromptRequestSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        sub = _own_subscription(request)
        _check_gym(request.gym, plan=data.get("plan"))  # type: ignore[attr-defined]
        plan = data.get("plan")
        if plan is not None and not plan.is_public and plan.pk != sub.plan_id:
            raise serializers.ValidationError({"plan": "Not found."})
        phone = data.get("phone_number") or request.user.phone_number  # type: ignore[union-attr]
        if not phone:
            raise serializers.ValidationError({"phone_number": "Enter the M-Pesa phone number to prompt."})
        payment = services.request_prompt(
            sub, by=request.user, plan=plan, period_count=data["period_count"], phone_number=phone
        )
        payment = _with_related(Payment.objects.filter(pk=payment.pk)).get()
        return Response(MyPaymentSerializer(payment).data, status=status.HTTP_202_ACCEPTED)


class MyPaymentCheckView(APIView):
    permission_classes = [IsAuthenticated, IsGymMember]

    @extend_schema(
        summary="Check my M-Pesa payment",
        request=None,
        responses=MyPaymentSerializer,
        tags=["account"],
    )
    def post(self, request: Request, pk: str) -> Response:
        payment = Payment.objects.filter(pk=pk, subscription__holder=request.user).first()
        if payment is None:
            raise Http404
        services.check_payment(payment)
        payment = _with_related(Payment.objects.filter(pk=payment.pk)).get()
        return Response(MyPaymentSerializer(payment).data)


# --- Safaricom ----------------------------------------------------------------------------------


class MpesaCallbackView(APIView):
    """Where Safaricom posts the result of an M-Pesa prompt. Not for people or apps."""

    permission_classes = [AllowAny]
    authentication_classes: list[Any] = []

    @extend_schema(
        summary="M-Pesa result callback (Safaricom only)",
        description=(
            "Safaricom posts the STK Push result here. The URL holds a secret per payment. "
            "Always answers `ResultCode: 0` so Safaricom doesn't retry; unknown or mismatched "
            "callbacks are logged and ignored."
        ),
        request=OpenApiTypes.OBJECT,
        responses=inline_serializer(
            "MpesaCallbackAck", {"ResultCode": serializers.IntegerField(), "ResultDesc": serializers.CharField()}
        ),
        tags=["payments"],
    )
    def post(self, request: Request, token: str) -> Response:
        services.handle_callback(token, request.data)
        return Response({"ResultCode": 0, "ResultDesc": "Accepted"})
