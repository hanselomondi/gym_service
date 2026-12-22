"""Inventory: the gym's equipment, and the stock it uses up.

**Equipment** is one machine or set (a treadmill, a dumbbell rack). Anyone on the team can
report it broken; only an admin puts it back in service or retires it:

    in_service --report_fault--> under_maintenance --return_to_service--> in_service
    in_service | under_maintenance --retire--> retired

Each fault opens a **Repair**, closed when the equipment is back in service. Its cost, if
any, becomes an expense.

A **StockItem** is something counted and reordered (towels, disinfectant). Every change to
what's on hand is a **StockMovement**: received, used, or a recount.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from django_fsm import ConcurrentTransitionMixin, FSMField, transition
from simple_history.models import HistoricalRecords

from apps.core.fsm import requires_role
from apps.core.models import TenantScopedModel
from apps.tenancy.models import Role

_admin = requires_role(Role.ADMIN)
_team = requires_role(Role.ADMIN, Role.STAFF, Role.INSTRUCTOR)


class EquipmentArea(models.TextChoices):
    CARDIO = "cardio", "Cardio"
    STRENGTH = "strength", "Strength"
    FREE_WEIGHTS = "free_weights", "Free weights"
    STUDIO = "studio", "Studio"
    OTHER = "other", "Other"


class EquipmentState(models.TextChoices):
    IN_SERVICE = "in_service", "In service"
    UNDER_MAINTENANCE = "under_maintenance", "Under maintenance"
    RETIRED = "retired", "Retired"


class MovementKind(models.TextChoices):
    RECEIVED = "received", "Received"
    USED = "used", "Used"
    COUNTED = "counted", "Counted"


class Equipment(ConcurrentTransitionMixin, TenantScopedModel):
    name = models.CharField(max_length=80)
    area = models.CharField(max_length=20, choices=EquipmentArea.choices, default=EquipmentArea.OTHER)
    serial = models.CharField(max_length=60, blank=True)
    notes = models.CharField(max_length=200, blank=True)
    purchased_on = models.DateField(null=True, blank=True)
    purchase_price_kes = models.PositiveIntegerField(null=True, blank=True)
    purchase_expense = models.ForeignKey(
        "expenses.Expense", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    state = FSMField(default=EquipmentState.IN_SERVICE, choices=EquipmentState.choices, protected=True)

    history = HistoricalRecords()

    class Meta:
        ordering = ["area", "name"]
        verbose_name_plural = "equipment"
        constraints = [
            models.CheckConstraint(condition=models.Q(state__in=EquipmentState.values), name="equipment_state_valid"),
            models.CheckConstraint(condition=models.Q(area__in=EquipmentArea.values), name="equipment_area_valid"),
        ]

    def __str__(self) -> str:
        return self.name

    @transition(
        field=state, source=EquipmentState.IN_SERVICE, target=EquipmentState.UNDER_MAINTENANCE, permission=_team
    )
    def report_fault(self, *, by: object = None, reason: str = "") -> None:
        """Run through `services.report_fault`, which opens a repair with `reason` as the problem."""

    @transition(
        field=state, source=EquipmentState.UNDER_MAINTENANCE, target=EquipmentState.IN_SERVICE, permission=_admin
    )
    def return_to_service(self, *, by: object = None, reason: str = "") -> None:
        """Run through `services.return_to_service`, which closes the repair and records its cost."""

    @transition(
        field=state,
        source=[EquipmentState.IN_SERVICE, EquipmentState.UNDER_MAINTENANCE],
        target=EquipmentState.RETIRED,
        permission=_admin,
    )
    def retire(self, *, by: object = None, reason: str = "") -> None:
        """For good: it stays in the history, and can't come back into service."""


class Repair(TenantScopedModel):
    equipment = models.ForeignKey(Equipment, on_delete=models.PROTECT, related_name="repairs")
    problem = models.CharField(max_length=200)
    opened_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+")
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    cost_kes = models.PositiveIntegerField(null=True, blank=True)
    expense = models.ForeignKey("expenses.Expense", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["equipment"], condition=models.Q(closed_at__isnull=True), name="one_open_repair_per_equipment"
            )
        ]

    def __str__(self) -> str:
        return f"{self.equipment}: {self.problem}"


class StockItem(TenantScopedModel):
    name = models.CharField(max_length=80)
    unit = models.CharField(max_length=20, default="pieces", help_text="What it's counted in, e.g. bottles.")
    on_hand = models.PositiveIntegerField(default=0)
    reorder_level = models.PositiveIntegerField(default=0, help_text="Reorder when on hand falls below this.")
    is_active = models.BooleanField(default=True, help_text="Off: no longer stocked. Its history stays.")

    history = HistoricalRecords()

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["gym", "name"], name="uniq_stock_item_name_per_gym")]

    def __str__(self) -> str:
        return self.name

    @property
    def needs_reorder(self) -> bool:
        return self.on_hand < self.reorder_level


class StockMovement(TenantScopedModel):
    item = models.ForeignKey(StockItem, on_delete=models.PROTECT, related_name="movements")
    kind = models.CharField(max_length=10, choices=MovementKind.choices)
    change = models.IntegerField(help_text="Added (positive) or taken away (negative).")
    on_hand_after = models.PositiveIntegerField()
    cost_kes = models.PositiveIntegerField(null=True, blank=True)
    note = models.CharField(max_length=200, blank=True)
    by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+")
    expense = models.ForeignKey("expenses.Expense", on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=models.Q(kind__in=MovementKind.values), name="movement_kind_valid"),
        ]
        indexes = [models.Index(fields=["gym", "item", "created_at"])]

    def __str__(self) -> str:
        return f"{self.item} {self.change:+d}"
