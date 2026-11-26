"""State-machine helpers shared by every stateful model (built on django-fsm-2).

Conventions for transition methods:
* the status field is an `FSMField(protected=True)`, so it can only change
  through a transition;
* transition methods accept keyword-only `by` (the acting user) and `reason`;
* transitions change state and validate only. Side effects (SMS, Daraja calls)
  belong in services, queued with `transaction.on_commit()`.

Every transition is written to `StateTransition` by `log_transition`.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from django.contrib.contenttypes.models import ContentType
from django.db import models
from django_fsm import FSMFieldMixin, Transition

from .models import StateTransition

TransitionPermission = Callable[[Any, Any], bool]


def requires_role(*roles: str) -> TransitionPermission:
    """Transition permission: the user must hold one of `roles` in the object's gym."""

    def check(instance: Any, user: Any) -> bool:
        from apps.tenancy.models import GymMembership

        if getattr(user, "is_platform_admin", False):
            return True
        if not getattr(user, "is_authenticated", False):
            return False
        return GymMembership.all_tenants.filter(
            gym_id=instance.gym_id, user=user, role__in=roles, state=GymMembership.State.ACTIVE
        ).exists()

    check.__name__ = f"requires_role({', '.join(roles)})"
    return check


def fsm_field(model: type[models.Model], name: str = "state") -> FSMFieldMixin:
    field = model._meta.get_field(name)
    if not isinstance(field, FSMFieldMixin):
        raise TypeError(f"{model.__name__}.{name} is not an FSM field")
    return field


def transition_names(model: type[models.Model], field_name: str = "state") -> set[str]:
    return {t.name for t in fsm_field(model, field_name).get_all_transitions(model)}


def available_transitions(instance: models.Model, user: Any, field_name: str = "state") -> list[Transition]:
    """Transitions allowed from the current state, with conditions met and permission granted."""
    field = fsm_field(type(instance), field_name)
    getter = getattr(instance, f"get_available_user_{field.name}_transitions")
    seen: dict[str, Transition] = {}
    for t in getter(user):
        seen.setdefault(t.name, t)
    return sorted(seen.values(), key=lambda t: t.name)


def log_transition(
    sender: type[models.Model],
    instance: models.Model,
    name: str,
    source: Any,
    target: Any,
    field: FSMFieldMixin | None = None,
    method_kwargs: dict[str, Any] | None = None,
    **_: Any,
) -> None:
    kwargs = method_kwargs or {}
    actor = kwargs.get("by")
    StateTransition.objects.create(
        gym_id=getattr(instance, "gym_id", None),
        content_type=ContentType.objects.get_for_model(sender),
        object_id=str(instance.pk),
        field=field.name if field is not None else "state",
        transition=name,
        source=str(source),
        target=str(target),
        actor=actor if getattr(actor, "pk", None) else None,
        reason=str(kwargs.get("reason") or ""),
    )


def history(instance: models.Model) -> Iterable[StateTransition]:
    return StateTransition.objects.filter(
        content_type=ContentType.objects.get_for_model(type(instance)), object_id=str(instance.pk)
    )
