"""The events API: running events, registering for them, and the public list."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from django.db.models import Count, Prefetch, Q, QuerySet
from django.http import Http404
from django.utils import timezone
from drf_spectacular.utils import extend_schema, extend_schema_field, extend_schema_view
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.phone import InvalidPhoneNumber, normalise_phone
from apps.core.api.permissions import IsGymMember, gym_role
from apps.core.api.serializers import AvailableTransitionsField, TenantModelSerializer
from apps.core.api.viewsets import TenantViewSet
from apps.payments.models import MPESA_MAX_AMOUNT_KES, Payment, PaymentMethod, PaymentState, mpesa_receipt_validator
from apps.payments.services import check_payment as check_mpesa_payment
from apps.tenancy.models import Gym, GymMembership, Role

from . import services
from .models import LIVE_REGISTRATION_STATES, Event, EventRegistration, EventState

STAFF_ROLES: set[str] = {Role.ADMIN, Role.STAFF}
EVERYONE: set[str] = {Role.ADMIN, Role.STAFF, Role.INSTRUCTOR, Role.CLIENT}
MAX_RANGE_DAYS = 42


def _phone(value: str) -> str:
    try:
        return normalise_phone(value)
    except InvalidPhoneNumber as exc:
        raise serializers.ValidationError(str(exc)) from exc


def _latest(payments: Any) -> Payment | None:
    return max(payments, key=lambda p: p.created_at, default=None)


# --- Serializers ----------------------------------------------------------------------------


class SpotPaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        fields = [
            "id",
            "reference",
            "amount_kes",
            "method",
            "state",
            "mpesa_receipt",
            "failure_reason",
            "refund_note",
            "paid_at",
            "created_at",
        ]
        read_only_fields = fields


class MyRegistrationSerializer(serializers.ModelSerializer):
    payment = serializers.SerializerMethodField(help_text="The latest payment for this spot, if it costs money.")

    class Meta:
        model = EventRegistration
        fields = ["id", "state", "price_kes", "payment", "created_at"]
        read_only_fields = fields

    @extend_schema_field(SpotPaymentSerializer(allow_null=True))
    def get_payment(self, registration: EventRegistration) -> dict | None:
        payment = _latest(registration.payments.all())
        return SpotPaymentSerializer(payment).data if payment else None


class EventSerializer(serializers.ModelSerializer):
    going_count = serializers.SerializerMethodField(help_text="Spots taken, including ones waiting for payment.")
    spots_left = serializers.SerializerMethodField(help_text="Null when there's no limit.")
    registration_open = serializers.SerializerMethodField(help_text="Whether members can register now.")
    my_registration = serializers.SerializerMethodField(
        help_text="Your spot: the one you hold, or else your latest. Null if you never registered."
    )
    can_join = serializers.SerializerMethodField(
        help_text="Whether you have the active membership that registering needs."
    )
    share_text = serializers.SerializerMethodField(
        help_text="An announcement to paste into the gym's WhatsApp group, or anywhere else."
    )
    available_transitions = AvailableTransitionsField()

    class Meta:
        model = Event
        fields = [
            "id",
            "title",
            "description",
            "location",
            "starts_at",
            "ends_at",
            "registration_closes_at",
            "capacity",
            "price_kes",
            "is_featured",
            "state",
            "going_count",
            "spots_left",
            "registration_open",
            "my_registration",
            "can_join",
            "share_text",
            "available_transitions",
            "created_at",
        ]
        read_only_fields = fields

    def _taken(self, event: Event) -> int:
        taken = getattr(event, "taken", None)
        return services.spots_taken(event) if taken is None else taken

    def get_going_count(self, event: Event) -> int:
        return self._taken(event)

    def get_spots_left(self, event: Event) -> int | None:
        return services.spots_left(event, self._taken(event))

    def get_registration_open(self, event: Event) -> bool:
        return services.registration_open(event)

    @extend_schema_field(MyRegistrationSerializer(allow_null=True))
    def get_my_registration(self, event: Event) -> dict | None:
        member = self.context.get("member")
        mine = [r for r in event.registrations.all() if member is not None and r.member_id == member.pk]
        if not mine:
            return None
        live = [r for r in mine if r.state in LIVE_REGISTRATION_STATES]
        chosen = live[0] if live else max(mine, key=lambda r: r.created_at)
        return MyRegistrationSerializer(chosen).data

    def get_can_join(self, event: Event) -> bool:
        return bool(self.context.get("can_join"))

    def get_share_text(self, event: Event) -> str:
        return services.share_text(event)


class EventWriteSerializer(TenantModelSerializer):
    class Meta:
        model = Event
        fields = [
            "title",
            "description",
            "location",
            "starts_at",
            "ends_at",
            "registration_closes_at",
            "capacity",
            "price_kes",
            "is_featured",
        ]
        extra_kwargs = {
            "price_kes": {"max_value": MPESA_MAX_AMOUNT_KES},
            "capacity": {"min_value": 1, "max_value": 10_000},
        }

    def validate_title(self, value: str) -> str:
        return " ".join(value.split())


class EventRangeSerializer(serializers.Serializer):
    when = serializers.ChoiceField(
        choices=[("upcoming", "Not ended yet"), ("past", "Ended")],
        default="upcoming",
        help_text="Ignored when `start` and `end` are given.",
    )
    start = serializers.DateField(required=False, help_text="Events running on or after this day, gym time.")
    end = serializers.DateField(
        required=False, help_text=f"…and on or before this one. At most {MAX_RANGE_DAYS} days after `start`."
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if ("start" in attrs) != ("end" in attrs):
            raise serializers.ValidationError({"end": "Give both `start` and `end`, or neither."})
        if "start" in attrs:
            days = (attrs["end"] - attrs["start"]).days
            if days < 0 or days >= MAX_RANGE_DAYS:
                raise serializers.ValidationError({"end": f"Between `start` and {MAX_RANGE_DAYS} days after it."})
        return attrs


class RegisterSerializer(serializers.Serializer):
    phone_number = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=32,
        help_text="Paid events: the phone to prompt. Default: the phone number on your account.",
    )

    def validate_phone_number(self, value: str) -> str:
        return _phone(value) if value.strip() else ""


class DeskRegisterSerializer(serializers.Serializer):
    member = serializers.PrimaryKeyRelatedField(
        queryset=GymMembership.all_tenants.all(), help_text="Their membership id (from People)."
    )
    method = serializers.ChoiceField(
        choices=[PaymentMethod.CASH, PaymentMethod.MPESA_CODE], required=False, help_text="Paid events only."
    )
    amount_kes = serializers.IntegerField(
        required=False, min_value=1, help_text="Paid events: the event's price, confirming exactly that was received."
    )
    mpesa_receipt = serializers.CharField(required=False, allow_blank=True, max_length=20)
    phone_number = serializers.CharField(required=False, allow_blank=True, max_length=32)

    def validate_member(self, value: GymMembership) -> GymMembership:
        if value.gym_id != self.context["request"].gym.id:
            raise serializers.ValidationError("Not found.")
        return value

    def validate_mpesa_receipt(self, value: str) -> str:
        value = value.strip().upper()
        if value:
            mpesa_receipt_validator(value)
        return value

    def validate_phone_number(self, value: str) -> str:
        return _phone(value) if value.strip() else ""

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs.get("method") == PaymentMethod.MPESA_CODE and not attrs.get("mpesa_receipt"):
            raise serializers.ValidationError({"mpesa_receipt": "Enter the M-Pesa code from the payment message."})
        if attrs.get("method") == PaymentMethod.CASH:
            attrs["mpesa_receipt"] = ""
        return attrs


class EventPersonSerializer(serializers.Serializer):
    id = serializers.UUIDField(help_text="Their membership id.")
    first_name = serializers.CharField(source="user.first_name")
    last_name = serializers.CharField(source="user.last_name")
    phone_number = serializers.CharField(source="user.phone_number")


class RegistrationSerializer(serializers.ModelSerializer):
    event_title = serializers.CharField(source="event.title", read_only=True)
    member = EventPersonSerializer(read_only=True)
    payments = SpotPaymentSerializer(many=True, read_only=True, help_text="Newest first.")
    refund_due_kes = serializers.SerializerMethodField(help_text="Money owed back to them; 0 if none.")
    available_transitions = AvailableTransitionsField()

    class Meta:
        model = EventRegistration
        fields = [
            "id",
            "event",
            "event_title",
            "member",
            "state",
            "price_kes",
            "payments",
            "refund_due_kes",
            "available_transitions",
            "created_at",
        ]
        read_only_fields = fields

    def get_refund_due_kes(self, registration: EventRegistration) -> int:
        return sum(p.amount_kes for p in registration.payments.all() if p.state == PaymentState.REFUND_DUE)


class RefundedSerializer(serializers.Serializer):
    note = serializers.CharField(max_length=255, help_text="How it was sent back, e.g. the refund's M-Pesa code.")


# --- Events ---------------------------------------------------------------------------------


def _my_membership(request: Request) -> GymMembership | None:
    return GymMembership.objects.filter(user=request.user, state=GymMembership.State.ACTIVE).first()


@extend_schema_view(
    list=extend_schema(
        summary="List events",
        description=(
            "Upcoming events (not ended yet) by default, or `when=past`, or the events running "
            "between two days. Members see published and cancelled ones; staff see drafts too."
        ),
        parameters=[EventRangeSerializer],
    ),
    retrieve=extend_schema(summary="Get an event"),
    create=extend_schema(
        summary="Add an event",
        description="Admins only. Starts as a draft; publish it to show it to members.",
        request=EventWriteSerializer,
        responses={201: EventSerializer},
    ),
    partial_update=extend_schema(
        summary="Change an event",
        description=(
            "Admins only, before it ends. Errors: 409 `event-locked` (price once anyone has "
            "registered, or a limit below the spots taken), `event-ended`."
        ),
        request=EventWriteSerializer,
    ),
    transition=extend_schema(
        summary="Publish or cancel an event",
        description=(
            "`publish`: members and the public site see it, and members can register. `cancel` "
            "(with a reason, which everyone registered is sent): every spot is cancelled and paid "
            "ones become refunds to send. Errors: 409 `invalid-transition`, 400 `reason-required`."
        ),
    ),
)
class EventViewSet(TenantViewSet):
    """Hikes, talks and challenges, and who's going."""

    model = Event
    serializer_class = EventSerializer
    fsm_field_name = "state"
    pagination_class = None
    http_method_names = ["get", "post", "patch", "head", "options"]
    read_roles = EVERYONE
    write_roles = {Role.ADMIN}

    def get_queryset(self) -> QuerySet:
        if getattr(self, "swagger_fake_view", False):  # schema generation has no tenant
            return super().get_queryset()
        queryset = (
            super()
            .get_queryset()
            .select_related("gym")
            .annotate(taken=Count("registrations", filter=Q(registrations__state__in=LIVE_REGISTRATION_STATES)))
            .prefetch_related(
                Prefetch(
                    "registrations",
                    queryset=EventRegistration.objects.prefetch_related("payments"),
                )
            )
        )
        if gym_role(self.request) not in STAFF_ROLES and not getattr(self.request.user, "is_platform_admin", False):
            queryset = queryset.exclude(state=EventState.DRAFT)
        return queryset

    def get_serializer_context(self) -> dict[str, Any]:
        context = dict(super().get_serializer_context())
        if getattr(self.request, "gym", None) is not None and self.request.user.is_authenticated:
            member = _my_membership(self.request)
            context["member"] = member
            context["can_join"] = member is not None and services.can_join(member)
        return context

    def _detail(self, event: Event, code: int = status.HTTP_200_OK) -> Response:
        event = self.get_queryset().get(pk=event.pk)
        return Response(self.get_serializer(event).data, status=code)

    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        query = EventRangeSerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        data = query.validated_data
        events = self.filter_queryset(self.get_queryset())
        if "start" in data:
            tz = ZoneInfo(request.gym.timezone)  # type: ignore[attr-defined]
            first = datetime.combine(data["start"], time(), tzinfo=tz)
            last = datetime.combine(data["end"] + timedelta(days=1), time(), tzinfo=tz)
            events = events.filter(starts_at__lt=last, ends_at__gt=first).order_by("starts_at")
        elif data["when"] == "past":
            events = events.filter(ends_at__lte=timezone.now()).order_by("-starts_at")
        else:
            events = events.filter(ends_at__gt=timezone.now()).order_by("starts_at")
        return Response(self.get_serializer(events, many=True).data)

    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        body = EventWriteSerializer(data=request.data, context=self.get_serializer_context())
        body.is_valid(raise_exception=True)
        data = body.validated_data
        services.check_times(
            starts_at=data["starts_at"],
            ends_at=data["ends_at"],
            registration_closes_at=data.get("registration_closes_at"),
        )
        event = body.save(gym=request.gym)  # type: ignore[attr-defined]
        return self._detail(event, status.HTTP_201_CREATED)

    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        event = self.get_object()
        body = EventWriteSerializer(event, data=request.data, partial=True, context=self.get_serializer_context())
        body.is_valid(raise_exception=True)
        event = services.change_event(event, **body.validated_data)
        return self._detail(event)

    def perform_transition(self, obj: Event, transition: str, *, by: Any, reason: str, data: dict[str, Any]) -> Event:
        if transition == "cancel":
            return services.cancel_event(obj, by=by, reason=reason)
        return super().perform_transition(obj, transition, by=by, reason=reason, data=data)

    # --- The member's own spot -----------------------------------------------------------

    def _me(self, request: Request) -> GymMembership:
        member = _my_membership(request)
        if member is None:
            raise Http404
        return member

    @extend_schema(
        summary="Take a spot",
        description=(
            "Free events: you're going. Paid events: an M-Pesa prompt goes to your phone (or "
            "`phone_number`) and the spot is held until it's answered; poll `check-payment`. "
            "Errors: 409 `registration-closed`, `event-full`, `membership-required`, "
            "`already-registered`, `payment-in-progress`, `mpesa-not-set-up`; 502 `mpesa-unavailable`."
        ),
        request=RegisterSerializer,
        responses=EventSerializer,
    )
    @action(detail=True, methods=["post"], permission_classes=[IsAuthenticated, IsGymMember])
    def register(self, request: Request, pk: str | None = None) -> Response:
        event = self.get_object()
        body = RegisterSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        phone = body.validated_data.get("phone_number") or request.user.phone_number  # type: ignore[union-attr]
        services.register(event, self._me(request), by=request.user, phone_number=phone)
        return self._detail(event)

    @extend_schema(
        summary="Give up my spot",
        description=(
            "Cancels your spot. A paid spot's fee isn't refunded. Errors: 404 if you have no spot, "
            "409 `invalid-transition` once the event has ended."
        ),
        request=None,
        responses=EventSerializer,
    )
    @action(detail=True, methods=["post"], permission_classes=[IsAuthenticated, IsGymMember])
    def leave(self, request: Request, pk: str | None = None) -> Response:
        event = self.get_object()
        registration = services.live_registration(event, self._me(request))
        if registration is None:
            raise Http404
        services.cancel_registration(registration, by=request.user, reason="", by_gym=False)
        return self._detail(event)

    @extend_schema(
        summary="Check my M-Pesa payment for a spot",
        description="Asks M-Pesa about your pending prompt for this event and returns the event.",
        request=None,
        responses=EventSerializer,
    )
    @action(
        detail=True,
        methods=["post"],
        url_path="check-payment",
        permission_classes=[IsAuthenticated, IsGymMember],
    )
    def check_payment(self, request: Request, pk: str | None = None) -> Response:
        event = self.get_object()
        pending = Payment.objects.filter(
            registration__event=event, registration__member=self._me(request), state=PaymentState.PENDING
        )
        for payment in pending:
            check_mpesa_payment(payment)
        return self._detail(event)

    # --- Staff: who's going --------------------------------------------------------------

    @extend_schema(
        methods=["GET"],
        summary="Who's registered",
        description="Admins and front desk. Every spot, cancelled ones included, oldest first.",
        responses=RegistrationSerializer(many=True),
    )
    @extend_schema(
        methods=["POST"],
        summary="Give someone a spot",
        description=(
            "Admins and front desk. For a paid event, record the cash or M-Pesa code you received "
            "(`amount_kes` must be the event's price). Errors: 400 `payment-required`; 409 "
            "`amount-changed`, `duplicate-mpesa-code` and the same as `register`."
        ),
        request=DeskRegisterSerializer,
        responses={201: RegistrationSerializer},
    )
    @action(detail=True, methods=["get", "post"])
    def registrations(self, request: Request, pk: str | None = None) -> Response:
        if gym_role(request) not in STAFF_ROLES and not getattr(request.user, "is_platform_admin", False):
            self.permission_denied(request, message="Only admins and the front desk see who's registered.")
        event = self.get_object()
        if request.method == "GET":
            rows = _registrations().filter(event=event).order_by("created_at")
            return Response(RegistrationSerializer(rows, many=True, context=self.get_serializer_context()).data)
        body = DeskRegisterSerializer(data=request.data, context=self.get_serializer_context())
        body.is_valid(raise_exception=True)
        data = body.validated_data
        registration = services.register_at_desk(
            event,
            data["member"],
            by=request.user,
            method=data.get("method", ""),
            amount_kes=data.get("amount_kes"),
            mpesa_receipt=data.get("mpesa_receipt", ""),
            phone_number=data.get("phone_number", ""),
        )
        row = _registrations().get(pk=registration.pk)
        return Response(
            RegistrationSerializer(row, context=self.get_serializer_context()).data, status=status.HTTP_201_CREATED
        )

    def get_permissions(self) -> Sequence[Any]:
        # Staff reading or adding spots: `registrations` checks its own roles.
        if self.action == "registrations":
            return [IsAuthenticated(), IsGymMember()]
        return super().get_permissions()


def _registrations() -> QuerySet:
    return EventRegistration.objects.select_related("event", "member__user").prefetch_related(
        Prefetch("payments", queryset=Payment.objects.order_by("-created_at"))
    )


# --- Spots, for staff -----------------------------------------------------------------------


class RegistrationFilterSerializer(serializers.Serializer):
    event = serializers.UUIDField(required=False)
    refund = serializers.ChoiceField(
        choices=[("due", "Money owed back")], required=False, help_text="`due`: spots with a refund to send."
    )


@extend_schema_view(
    list=extend_schema(
        summary="List event spots",
        description="Admins and front desk. Filter by `event`, or `refund=due` for refunds to send.",
        parameters=[RegistrationFilterSerializer],
    ),
    retrieve=extend_schema(summary="Get an event spot"),
    create=extend_schema(exclude=True),
    transition=extend_schema(
        summary="Cancel someone's spot",
        description=(
            "`cancel`: the gym cancels this spot; they're told, and a paid spot becomes a refund "
            "to send. Errors: 409 `invalid-transition`."
        ),
    ),
)
class EventRegistrationViewSet(TenantViewSet):
    """Spots at events, for the front desk."""

    model = EventRegistration
    serializer_class = RegistrationSerializer
    fsm_field_name = "state"
    pagination_class = None
    http_method_names = ["get", "post", "head", "options"]
    read_roles = STAFF_ROLES
    write_roles = STAFF_ROLES

    def get_queryset(self) -> QuerySet:
        if getattr(self, "swagger_fake_view", False):
            return super().get_queryset()
        return _registrations().order_by("created_at")

    def list(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        query = RegistrationFilterSerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        rows = self.filter_queryset(self.get_queryset())
        if "event" in query.validated_data:
            rows = rows.filter(event_id=query.validated_data["event"])
        if query.validated_data.get("refund") == "due":
            rows = rows.filter(payments__state=PaymentState.REFUND_DUE).distinct()
        return Response(self.get_serializer(rows, many=True).data)

    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        raise Http404  # spots are added through /events/{id}/registrations/

    def perform_transition(
        self, obj: EventRegistration, transition: str, *, by: Any, reason: str, data: dict[str, Any]
    ) -> EventRegistration:
        services.cancel_registration(obj, by=by, reason=reason, by_gym=True)
        return self.get_queryset().get(pk=obj.pk)

    @extend_schema(
        summary="Mark a refund sent",
        description=(
            "After sending the money back yourself (M-Pesa or cash), say how in `note`. Every "
            "refund owed on this spot is marked sent. Errors: 404 if none is owed."
        ),
        request=RefundedSerializer,
        responses=RegistrationSerializer,
    )
    @action(detail=True, methods=["post"])
    def refunded(self, request: Request, pk: str | None = None) -> Response:
        registration = self.get_object()
        body = RefundedSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        owed = list(registration.payments.filter(state=PaymentState.REFUND_DUE))
        if not owed:
            raise Http404
        for payment in owed:
            services.mark_refunded(payment, by=request.user, note=body.validated_data["note"])
        return Response(self.get_serializer(self.get_queryset().get(pk=registration.pk)).data)


# --- Public ---------------------------------------------------------------------------------


class PublicEventSerializer(serializers.ModelSerializer):
    spots_left = serializers.SerializerMethodField(help_text="Null when there's no limit.")
    registration_open = serializers.SerializerMethodField()

    class Meta:
        model = Event
        fields = [
            "id",
            "title",
            "description",
            "location",
            "starts_at",
            "ends_at",
            "capacity",
            "price_kes",
            "is_featured",
            "spots_left",
            "registration_open",
        ]
        read_only_fields = fields

    def get_spots_left(self, event: Event) -> int | None:
        return services.spots_left(event, event.taken)  # type: ignore[attr-defined]

    def get_registration_open(self, event: Event) -> bool:
        return services.registration_open(event)


@extend_schema(
    summary="A gym's upcoming events, for its public site",
    description="Published events that haven't ended, featured first, then by start. No authentication.",
    responses=PublicEventSerializer(many=True),
    tags=["public"],
    auth=[],
)
class PublicEventsView(APIView):
    permission_classes = [AllowAny]
    authentication_classes: list = []

    def get(self, request: Request, slug: str) -> Response:
        gym = Gym.objects.filter(slug=slug, is_active=True).first()
        if gym is None:
            raise Http404
        events = (
            Event.all_tenants.filter(gym=gym, state=EventState.PUBLISHED, ends_at__gt=timezone.now())
            .annotate(taken=Count("registrations", filter=Q(registrations__state__in=LIVE_REGISTRATION_STATES)))
            .order_by("-is_featured", "starts_at")
        )
        return Response(PublicEventSerializer(events, many=True).data)
