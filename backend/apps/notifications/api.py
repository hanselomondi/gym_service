"""Inbox, push and settings for each person; campaigns for admins."""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.db.models import QuerySet
from django.http import Http404
from django.utils import timezone
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.decorators import action
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api.errors import ProblemError
from apps.core.api.permissions import IsGymMember
from apps.core.api.serializers import AvailableTransitionsField, TenantModelSerializer
from apps.core.api.viewsets import TenantViewSet
from apps.events.models import Event, EventState
from apps.messaging.models import PushSubscription
from apps.messaging.push import push_enabled
from apps.subscriptions.models import PlanCategory
from apps.tenancy.models import GymMembership, Role

from . import services
from .audiences import Target
from .models import Audience, Campaign, Notification, NotificationKind

# --- The person's own inbox ------------------------------------------------------------------


class NotificationSerializer(serializers.ModelSerializer):
    kind = serializers.ChoiceField(choices=NotificationKind.choices, read_only=True)
    read = serializers.SerializerMethodField()

    class Meta:
        model = Notification
        fields = ["id", "kind", "title", "body", "link", "read", "created_at"]
        read_only_fields = fields

    def get_read(self, item: Notification) -> bool:
        return item.read_at is not None


class InboxQuerySerializer(serializers.Serializer):
    unread = serializers.BooleanField(required=False, default=False, help_text="Only ones not read yet.")


def _mine(request: Request) -> QuerySet[Notification]:
    return Notification.objects.filter(user=request.user)


class MyNotificationsView(ListAPIView):
    permission_classes = [IsAuthenticated, IsGymMember]
    serializer_class = NotificationSerializer

    def get_queryset(self) -> QuerySet[Notification]:
        if getattr(self, "swagger_fake_view", False):  # schema generation has no tenant
            return Notification.all_tenants.none()
        query = InboxQuerySerializer(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        mine = _mine(self.request)
        return mine.filter(read_at__isnull=True) if query.validated_data["unread"] else mine

    @extend_schema(
        summary="My inbox",
        description="Everything the gym in X-Gym told you, newest first: its messages, reminders and changes.",
        parameters=[InboxQuerySerializer],
        tags=["account"],
    )
    def get(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return super().get(request, *args, **kwargs)


UnreadSerializer = inline_serializer("Unread", {"unread": serializers.IntegerField()})


class MyUnreadView(APIView):
    permission_classes = [IsAuthenticated, IsGymMember]

    @extend_schema(summary="How many I haven't read", responses=UnreadSerializer, tags=["account"])
    def get(self, request: Request) -> Response:
        return Response({"unread": _mine(request).filter(read_at__isnull=True).count()})


class MyNotificationReadView(APIView):
    permission_classes = [IsAuthenticated, IsGymMember]

    @extend_schema(summary="Mark one read", request=None, responses=NotificationSerializer, tags=["account"])
    def post(self, request: Request, pk: str) -> Response:
        item = _mine(request).filter(pk=pk).first()
        if item is None:
            raise Http404
        services.mark_read([item])
        item.refresh_from_db()
        return Response(NotificationSerializer(item).data)


class MyNotificationsReadAllView(APIView):
    permission_classes = [IsAuthenticated, IsGymMember]

    @extend_schema(
        summary="Mark all read",
        request=None,
        responses=inline_serializer("MarkedRead", {"marked": serializers.IntegerField()}),
        tags=["account"],
    )
    def post(self, request: Request) -> Response:
        marked = _mine(request).filter(read_at__isnull=True).update(read_at=timezone.now())
        return Response({"marked": marked})


# --- Push and settings -----------------------------------------------------------------------


class PushKeysSerializer(serializers.Serializer):
    p256dh = serializers.CharField(max_length=200)
    auth = serializers.CharField(max_length=100)


class PushSubscriptionSerializer(serializers.Serializer):
    endpoint = serializers.URLField(max_length=1000, help_text="From the browser's PushSubscription.")
    keys = PushKeysSerializer()


class PushEndpointSerializer(serializers.Serializer):
    endpoint = serializers.URLField(max_length=1000)


class MyPushSubscriptionsView(APIView):
    permission_classes = [IsAuthenticated, IsGymMember]

    @extend_schema(
        summary="Turn on notifications on this device",
        description=(
            "Send the browser's push subscription (`PushSubscription.toJSON()`). The same device "
            "signed in as someone else moves to them. 400 `push-off` when this server has no push keys."
        ),
        request=PushSubscriptionSerializer,
        responses={201: None},
        tags=["account"],
    )
    def post(self, request: Request) -> Response:
        if not push_enabled():
            raise PushOff()
        body = PushSubscriptionSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        PushSubscription.objects.update_or_create(
            gym=request.gym,  # type: ignore[attr-defined]
            endpoint=data["endpoint"],
            defaults={"user": request.user, "p256dh": data["keys"]["p256dh"], "auth": data["keys"]["auth"]},
        )
        return Response(status=status.HTTP_201_CREATED)


class MyPushSubscriptionForgetView(APIView):
    permission_classes = [IsAuthenticated, IsGymMember]

    @extend_schema(
        summary="Turn off notifications on this device",
        request=PushEndpointSerializer,
        responses={204: None},
        tags=["account"],
    )
    def post(self, request: Request) -> Response:
        body = PushEndpointSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        PushSubscription.objects.filter(user=request.user, endpoint=body.validated_data["endpoint"]).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class PushOff(ProblemError):
    status_code = 400
    code = "push-off"
    title = "Notifications aren't available"
    default_detail = "This server isn't set up to send notifications to phones and browsers."


class NotificationSettingsSerializer(serializers.Serializer):
    campaign_sms = serializers.BooleanField(help_text="Get the gym's news by SMS. Reminders and receipts always come.")
    push_available = serializers.BooleanField(read_only=True, help_text="Whether this server can send push.")


class MyNotificationSettingsView(APIView):
    permission_classes = [IsAuthenticated, IsGymMember]

    def _membership(self, request: Request) -> GymMembership:
        return GymMembership.objects.get(user=request.user)

    def _data(self, membership: GymMembership) -> dict[str, Any]:
        return {"campaign_sms": membership.campaign_sms, "push_available": push_enabled()}

    @extend_schema(summary="My notification settings", responses=NotificationSettingsSerializer, tags=["account"])
    def get(self, request: Request) -> Response:
        return Response(self._data(self._membership(request)))

    @extend_schema(
        summary="Change my notification settings",
        request=NotificationSettingsSerializer,
        responses=NotificationSettingsSerializer,
        tags=["account"],
    )
    def patch(self, request: Request) -> Response:
        body = NotificationSettingsSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        membership = self._membership(request)
        membership.campaign_sms = body.validated_data["campaign_sms"]
        membership.save(update_fields=["campaign_sms", "updated_at"])
        return Response(self._data(membership))


class PublicPushKeyView(APIView):
    permission_classes = [AllowAny]
    authentication_classes: list[Any] = []

    @extend_schema(
        summary="Push public key",
        description="The VAPID public key browsers subscribe with. Empty when push is off.",
        responses=inline_serializer("PushKey", {"public_key": serializers.CharField()}),
        tags=["public"],
    )
    def get(self, request: Request) -> Response:
        return Response({"public_key": settings.VAPID_PUBLIC_KEY if push_enabled() else ""})


# --- Campaigns -------------------------------------------------------------------------------


class TargetSerializer(TenantModelSerializer):
    """Who to send to. Some audiences need a detail: a plan category, a number of days, an event."""

    plan_category = serializers.ChoiceField(
        choices=PlanCategory.choices, required=False, allow_blank=True, help_text="For `plan_category`."
    )
    within_days = serializers.IntegerField(
        min_value=1, max_value=60, required=False, allow_null=True, help_text="For `expiring`."
    )
    event = serializers.PrimaryKeyRelatedField(
        queryset=Event.all_tenants.all(), required=False, allow_null=True, help_text="For `event`."
    )

    class Meta:
        model = Campaign
        fields = ["audience", "plan_category", "within_days", "event"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        attrs = super().validate(attrs)
        audience = attrs["audience"]
        needs = {
            Audience.PLAN_CATEGORY: ("plan_category", "Choose the kind of plan."),
            Audience.EXPIRING: ("within_days", "Say within how many days."),
            Audience.EVENT: ("event", "Choose the event."),
        }
        for kind, (field, message) in needs.items():
            if audience == kind and not attrs.get(field):
                raise serializers.ValidationError({field: message})
            if audience != kind:
                attrs[field] = None if field != "plan_category" else ""
        event = attrs.get("event")
        if event is not None and (event.state != EventState.PUBLISHED or event.ends_at <= timezone.now()):
            raise serializers.ValidationError({"event": "Choose a published event that hasn't ended."})
        return attrs


class CampaignWriteSerializer(TargetSerializer):
    title = serializers.CharField(max_length=80, help_text="The inbox and push headline.")
    body = serializers.CharField(max_length=640, help_text="The message. SMS sends it after the gym's name.")
    send_at = serializers.DateTimeField(
        required=False, allow_null=True, help_text="When to send it. Empty sends it now."
    )

    class Meta(TargetSerializer.Meta):
        fields = [*TargetSerializer.Meta.fields, "title", "body", "sms", "send_at"]


class ReachRequestSerializer(TargetSerializer):
    body = serializers.CharField(max_length=640, required=False, allow_blank=True, default="")

    class Meta(TargetSerializer.Meta):
        fields = [*TargetSerializer.Meta.fields, "body"]


class AllowanceSerializer(serializers.Serializer):
    month = serializers.DateField(help_text="The first day of the month it's for (gym time).")
    allowance = serializers.IntegerField(help_text="Campaign SMS parts included each month.")
    used = serializers.IntegerField()
    left = serializers.IntegerField()


class ReachSerializer(serializers.Serializer):
    people = serializers.IntegerField(help_text="Who gets it in their inbox (and by push, where turned on).")
    by_sms = serializers.IntegerField(help_text="Of them, who has a phone number and takes the gym's news by SMS.")
    sms_parts_each = serializers.IntegerField(help_text="SMS parts the message takes; 0 with no message yet.")
    sms_parts = serializers.IntegerField(help_text="by_sms times sms_parts_each.")
    sms_fits = serializers.BooleanField(help_text="Whether that fits in what's left this month.")
    allowance = AllowanceSerializer()


def _allowance(allowance: services.Allowance) -> dict[str, Any]:
    return {"month": allowance.month, "allowance": allowance.allowance, "used": allowance.used, "left": allowance.left}


class CampaignSerializer(serializers.ModelSerializer):
    audience_label = serializers.SerializerMethodField(help_text="Who it's for, in words.")
    created_by_name = serializers.SerializerMethodField()
    available_transitions = AvailableTransitionsField()

    class Meta:
        model = Campaign
        fields = [
            "id",
            "title",
            "body",
            "audience",
            "audience_label",
            "plan_category",
            "within_days",
            "event",
            "sms",
            "send_at",
            "state",
            "sent_at",
            "recipients",
            "sms_sent",
            "sms_segments",
            "sms_note",
            "created_by_name",
            "available_transitions",
            "created_at",
        ]
        read_only_fields = fields

    def get_audience_label(self, campaign: Campaign) -> str:
        if campaign.audience == Audience.PLAN_CATEGORY:
            return f"Members on a {PlanCategory(campaign.plan_category).label.lower()} plan"
        if campaign.audience == Audience.EXPIRING:
            return f"Members whose plan ends within {campaign.within_days} days"
        if campaign.audience == Audience.EVENT:
            return f"People going to {campaign.event.title}"  # type: ignore[union-attr]
        return Audience(campaign.audience).label

    def get_created_by_name(self, campaign: Campaign) -> str:
        user = campaign.created_by
        return f"{user.first_name} {user.last_name}".strip() or user.username


class CampaignViewSet(TenantViewSet):
    """Messages admins send to everyone or a group, now or later."""

    model = Campaign
    serializer_class = CampaignSerializer
    fsm_field_name = "state"
    http_method_names = ["get", "post", "head", "options"]
    read_roles = {Role.ADMIN}
    write_roles = {Role.ADMIN}

    def get_queryset(self) -> QuerySet:
        return super().get_queryset().select_related("event", "created_by")

    @extend_schema(
        summary="Send or schedule a message",
        description=(
            "Everyone in the audience gets it in their inbox, and by push where they turned it on. "
            "With `sms`, it also goes by SMS to those who take the gym's news by SMS, if the "
            "month's allowance covers all of them; otherwise `sms_note` says why it didn't. "
            "Without `send_at` it goes now. Errors: 400 `send-time-passed`."
        ),
        request=CampaignWriteSerializer,
        responses={201: CampaignSerializer},
    )
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        body = CampaignWriteSerializer(data=request.data, context=self.get_serializer_context())
        body.is_valid(raise_exception=True)
        campaign = services.create_campaign(request.gym, by=request.user, **body.validated_data)  # type: ignore[attr-defined]
        return Response(self.get_serializer(campaign).data, status=status.HTTP_201_CREATED)

    @extend_schema(
        summary="Who a message would reach",
        description="Counts for the composer: people, SMS parts, and whether SMS fits this month's allowance.",
        request=ReachRequestSerializer,
        responses=ReachSerializer,
    )
    @action(detail=False, methods=["post"])
    def reach(self, request: Request) -> Response:
        body = ReachRequestSerializer(data=request.data, context=self.get_serializer_context())
        body.is_valid(raise_exception=True)
        data = body.validated_data
        target = Target(
            audience=data["audience"],
            plan_category=data.get("plan_category", ""),
            within_days=data.get("within_days"),
            event=data.get("event"),
        )
        result = services.reach(request.gym, target, data["body"])  # type: ignore[attr-defined]
        return Response(
            {
                "people": result.people,
                "by_sms": result.by_sms,
                "sms_parts_each": result.sms_parts_each,
                "sms_parts": result.sms_parts,
                "sms_fits": result.sms_fits,
                "allowance": _allowance(result.allowance),
            }
        )

    @extend_schema(summary="This month's campaign SMS", responses=AllowanceSerializer)
    @action(detail=False, methods=["get"])
    def allowance(self, request: Request) -> Response:
        return Response(_allowance(services.sms_allowance(request.gym)))  # type: ignore[attr-defined]
