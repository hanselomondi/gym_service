"""Base viewset for every tenant-scoped resource.

Inherit from `TenantViewSet` and set `model`, `serializer_class` and, where
needed, `read_roles` / `write_roles`. You get, without writing them again:

* tenant filtering (manager + `TenantFilterBackend`), 404 for other gyms' objects;
* gym membership and role checks;
* `gym` set on create;
* for stateful models: `POST {id}/transitions/{name}/` (see `TransitionMixin`).
"""

from __future__ import annotations

from typing import Any, ClassVar

from django.db import models, transaction
from django.http import Http404
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import exceptions, viewsets
from rest_framework.decorators import action
from rest_framework.filters import BaseFilterBackend, OrderingFilter
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from apps.core.fsm import fsm_field, transition_names
from apps.tenancy.models import Role

from .errors import InvalidTransition
from .permissions import HasGymRole, IsGymMember
from .serializers import TransitionRequestSerializer


class TenantFilterBackend(BaseFilterBackend):
    """Second line of defence: filter by the request's gym even if the manager already did."""

    def filter_queryset(self, request: Request, queryset: models.QuerySet, view: Any) -> models.QuerySet:
        return queryset.filter(gym=request.gym)  # type: ignore[attr-defined]


class TransitionMixin:
    """Generic state-transition endpoint for models with an FSM field."""

    fsm_field_name: ClassVar[str | None] = None
    # Body of the transition request. Subclass TransitionRequestSerializer when a transition
    # needs more than a reason (for example the time a visit is confirmed for); the extra
    # fields reach `perform_transition` as `data`.
    transition_request_serializer: ClassVar[type[TransitionRequestSerializer]] = TransitionRequestSerializer

    @extend_schema(
        summary="Run a state transition",
        description=(
            "Runs the named transition. Valid names for an object are listed in its "
            "`available_transitions`. Returns 409 `invalid-transition` if the object's current "
            "state does not allow it, and 403 if your role does not."
        ),
        request=TransitionRequestSerializer,
        parameters=[OpenApiParameter("transition", str, OpenApiParameter.PATH)],
    )
    @action(detail=True, methods=["post"], url_path=r"transitions/(?P<transition>[a-z_]+)")
    def transition(self, request: Request, pk: str | None = None, transition: str = "") -> Response:
        view: Any = self
        model = view.model
        field_name = self.fsm_field_name or "state"
        if self.fsm_field_name is None or transition not in transition_names(model, field_name):
            raise Http404

        body = self.transition_request_serializer(data=request.data)
        body.is_valid(raise_exception=True)

        obj = view.get_object()
        with transaction.atomic():
            obj = model.objects.select_for_update().get(pk=obj.pk)
            field = fsm_field(model, field_name)
            current = getattr(obj, field_name)
            allowed = {t.name: t for t in getattr(obj, f"get_available_{field.name}_transitions")() if t}
            if transition not in allowed:
                raise InvalidTransition(
                    f"Cannot '{transition}' a {model._meta.verbose_name} that is '{current}'.",
                    current_state=current,
                )
            if not allowed[transition].has_perm(obj, request.user):
                raise exceptions.PermissionDenied("Your role does not allow this transition.")
            data = dict(body.validated_data)
            reason = data.pop("reason", "")
            obj = self.perform_transition(obj, transition, by=request.user, reason=reason, data=data)

        return Response(view.get_serializer(obj).data)

    def perform_transition(self, obj: Any, transition: str, *, by: Any, reason: str, data: dict[str, Any]) -> Any:
        """Run the checked transition on the locked object and save it.

        Override when a transition has to go through a service, because it changes other
        rows too (for example voiding a payment removes the periods it paid for).
        """
        getattr(obj, transition)(by=by, reason=reason)
        obj.save()
        return obj


class TenantViewSet(TransitionMixin, viewsets.ModelViewSet):
    model: ClassVar[type[models.Model]]
    read_roles: ClassVar[set[str]] = {Role.ADMIN}
    write_roles: ClassVar[set[str]] = {Role.ADMIN}

    filter_backends = [TenantFilterBackend, DjangoFilterBackend, OrderingFilter]
    permission_classes = [IsAuthenticated, IsGymMember, HasGymRole]
    ordering_fields = ["created_at"]

    def get_queryset(self) -> models.QuerySet:
        if getattr(self, "swagger_fake_view", False):  # schema generation has no tenant
            return self.model.all_tenants.none()  # type: ignore[attr-defined]
        return self.model.objects.all()  # type: ignore[attr-defined]

    def perform_create(self, serializer: Any) -> None:
        serializer.save(gym=self.request.gym)  # type: ignore[attr-defined]
