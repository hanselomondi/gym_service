"""Inventory changes that touch more than one row: repairs, expenses and stock counts.

Equipment state changes come here from the API's transition endpoint, with the row already
locked. Stock changes lock the item, so two people recording at once can't lose a count.
"""

from __future__ import annotations

from typing import Any

from django.db import transaction
from django.db.models import F
from django.utils import timezone
from rest_framework import status

from apps.core.api.errors import ProblemError
from apps.expenses.models import ExpenseCategory, ExpenseSource
from apps.expenses.services import record_expense
from apps.tenancy.models import Gym

from .models import Equipment, MovementKind, Repair, StockItem, StockMovement


class NotEnoughStock(ProblemError):
    status_code = status.HTTP_409_CONFLICT
    code = "not-enough-stock"
    title = "Not enough in stock"
    default_detail = "That's more than is on hand. Count it again if the number is wrong."


class StockItemArchived(ProblemError):
    status_code = status.HTTP_409_CONFLICT
    code = "stock-item-archived"
    title = "No longer stocked"
    default_detail = "This item is no longer stocked. Stock it again to record changes."


class ProblemRequired(ProblemError):
    status_code = status.HTTP_400_BAD_REQUEST
    code = "problem-required"
    title = "Say what's wrong"
    default_detail = "Describe the problem, so whoever fixes it knows what to look at."


# --- Equipment -----------------------------------------------------------------------------


@transaction.atomic
def add_equipment(gym: Gym, *, by: Any, paid_with: str = "", **fields: Any) -> Equipment:
    """Adds equipment. With a price and `paid_with`, the purchase is also an expense."""
    equipment = Equipment.objects.create(gym=gym, **fields)
    if equipment.purchase_price_kes and paid_with:
        equipment.purchase_expense = record_expense(
            gym,
            by=by,
            amount_kes=equipment.purchase_price_kes,
            category=ExpenseCategory.EQUIPMENT,
            description=f"Bought {equipment.name}",
            method=paid_with,
            source=ExpenseSource.PURCHASE,
            spent_on=equipment.purchased_on,
        )
        equipment.save(update_fields=["purchase_expense", "updated_at"])
    return equipment


def open_repair(equipment: Equipment) -> Repair | None:
    return equipment.repairs.filter(closed_at__isnull=True).first()


def report_fault(equipment: Equipment, *, by: Any, problem: str) -> Equipment:
    problem = problem.strip()
    if not problem:
        raise ProblemRequired()
    equipment.report_fault(by=by, reason=problem)
    equipment.save()
    Repair.objects.create(gym=equipment.gym, equipment=equipment, problem=problem[:200], opened_by=_person(by))
    return equipment


def return_to_service(
    equipment: Equipment, *, by: Any, cost_kes: int | None = None, paid_with: str = "", note: str = ""
) -> Equipment:
    """Back in service. A repair cost paid with `paid_with` becomes a Repairs expense."""
    equipment.return_to_service(by=by, reason=note)
    equipment.save()
    repair = open_repair(equipment)
    if repair is not None:
        repair.closed_at = timezone.now()
        repair.closed_by = _person(by)
        if cost_kes:
            repair.cost_kes = cost_kes
            repair.expense = record_expense(
                equipment.gym,
                by=by,
                amount_kes=cost_kes,
                category=ExpenseCategory.REPAIRS,
                description=f"Repair: {equipment.name} ({repair.problem})",
                method=paid_with,
                source=ExpenseSource.REPAIR,
            )
        repair.save()
    return equipment


def retire(equipment: Equipment, *, by: Any, reason: str = "") -> Equipment:
    equipment.retire(by=by, reason=reason)
    equipment.save()
    equipment.repairs.filter(closed_at__isnull=True).update(closed_at=timezone.now(), closed_by=_person(by))
    return equipment


# --- Stock ---------------------------------------------------------------------------------


@transaction.atomic
def add_stock_item(gym: Gym, *, by: Any, on_hand: int = 0, **fields: Any) -> StockItem:
    item = StockItem.objects.create(gym=gym, on_hand=on_hand, **fields)
    if on_hand:
        StockMovement.objects.create(
            gym=gym, item=item, kind=MovementKind.COUNTED, change=on_hand, on_hand_after=on_hand, by=_person(by)
        )
    return item


@transaction.atomic
def receive(
    item: StockItem, *, by: Any, quantity: int, cost_kes: int | None = None, paid_with: str = "", note: str = ""
) -> StockMovement:
    """Stock arrived. What it cost, paid with `paid_with`, becomes a Supplies expense."""
    item = _locked(item)
    expense = None
    if cost_kes:
        expense = record_expense(
            item.gym,
            by=by,
            amount_kes=cost_kes,
            category=ExpenseCategory.SUPPLIES,
            description=f"{item.name}: {quantity} {item.unit}",
            method=paid_with,
            source=ExpenseSource.STOCK,
        )
    return _move(item, MovementKind.RECEIVED, quantity, by=by, note=note, cost_kes=cost_kes, expense=expense)


@transaction.atomic
def use(item: StockItem, *, by: Any, quantity: int, note: str = "") -> StockMovement:
    item = _locked(item)
    if quantity > item.on_hand:
        raise NotEnoughStock(f"Only {item.on_hand} {item.unit} on hand.")
    return _move(item, MovementKind.USED, -quantity, by=by, note=note)


@transaction.atomic
def count(item: StockItem, *, by: Any, on_hand: int, note: str = "") -> StockMovement:
    """A recount: what's really there, whatever the records said."""
    item = _locked(item)
    return _move(item, MovementKind.COUNTED, on_hand - item.on_hand, by=by, note=note)


def _locked(item: StockItem) -> StockItem:
    item = StockItem.objects.select_for_update().get(pk=item.pk)
    if not item.is_active:
        raise StockItemArchived()
    return item


def _move(item: StockItem, kind: str, change: int, *, by: Any, note: str, **extra: Any) -> StockMovement:
    StockItem.objects.filter(pk=item.pk).update(on_hand=F("on_hand") + change, updated_at=timezone.now())
    item.refresh_from_db(fields=["on_hand", "updated_at"])
    return StockMovement.objects.create(
        gym=item.gym,
        item=item,
        kind=kind,
        change=change,
        on_hand_after=item.on_hand,
        note=note[:200],
        by=_person(by),
        **extra,
    )


def _person(by: Any) -> Any:
    return by if getattr(by, "is_authenticated", False) else None
