"""Shared base models.

* `BaseModel`: UUID primary key and timestamps. UUIDs keep IDs unguessable,
  which matters in a multi-tenant API.
* `TenantScopedModel`: adds the `gym` foreign key and a manager that only ever
  returns rows of the current gym (see `tenant_context`).
* `StateTransition`: one audit row for every state-machine transition, on any
  model (written by `apps.core.fsm.log_transition`).
"""

from __future__ import annotations

import uuid
from typing import Any

from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.db import models

from . import tenant_context


class BaseModel(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class TenantQuerySet(models.QuerySet):
    def for_gym(self, gym: Any) -> TenantQuerySet:
        return self.filter(gym=gym)


class TenantManager(models.Manager.from_queryset(TenantQuerySet)):  # type: ignore[misc]
    """Default manager: filters every query by the gym in context."""

    def get_queryset(self) -> TenantQuerySet:
        qs = super().get_queryset()
        current = tenant_context.get_current()
        if current is None:
            raise tenant_context.TenantContextMissing(
                f"{self.model.__name__} queried without a tenant in context. "
                "Use tenant_context.use_gym(gym), or Model.all_tenants for platform-wide code."
            )
        if current is tenant_context.ALL_TENANTS:
            return qs
        return qs.filter(gym=current)


class TenantScopedModel(BaseModel):
    gym = models.ForeignKey("tenancy.Gym", on_delete=models.PROTECT, related_name="+")

    # Declared first, so it is Django's `_default_manager`. Library internals
    # (django-filter, unique validators, migrations) use the default manager
    # outside any request; they need it unscoped. It is also the explicit,
    # greppable escape hatch for platform-wide code (admin, jobs, reports).
    all_tenants = models.Manager.from_queryset(TenantQuerySet)()
    # What application code uses: always filtered to the gym in context.
    objects = TenantManager()

    class Meta:
        abstract = True

    def save(self, *args: Any, **kwargs: Any) -> None:
        if self.gym_id is None:
            gym = tenant_context.get_current_gym()
            if gym is None:
                raise tenant_context.TenantContextMissing(
                    f"Cannot save {type(self).__name__} without a gym: set one or use use_gym()."
                )
            self.gym = gym
        super().save(*args, **kwargs)


class StateTransition(models.Model):
    """Audit trail of every state change, for every state machine."""

    id = models.BigAutoField(primary_key=True)
    gym = models.ForeignKey("tenancy.Gym", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    content_type = models.ForeignKey(ContentType, on_delete=models.PROTECT)
    object_id = models.CharField(max_length=64)
    field = models.CharField(max_length=64)
    transition = models.CharField(max_length=64)
    source = models.CharField(max_length=64)
    target = models.CharField(max_length=64)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    reason = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["content_type", "object_id", "created_at"])]
        ordering = ["created_at", "id"]

    def __str__(self) -> str:
        return f"{self.content_type.model}:{self.object_id} {self.source}→{self.target} ({self.transition})"
