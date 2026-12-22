"""Recording expenses. Inventory calls `record_expense` for repairs and purchases."""

from __future__ import annotations

from typing import Any

from apps.subscriptions.services import gym_today
from apps.tenancy.models import Gym

from .models import Expense, ExpenseSource


def record_expense(
    gym: Gym,
    *,
    by: Any,
    amount_kes: int,
    category: str,
    description: str,
    method: str,
    source: str = ExpenseSource.MANUAL,
    spent_on: Any = None,
) -> Expense:
    return Expense.objects.create(
        gym=gym,
        spent_on=spent_on or gym_today(gym),
        amount_kes=amount_kes,
        category=category,
        description=description[:200],
        method=method,
        source=source,
        recorded_by=by if getattr(by, "is_authenticated", False) else None,
    )
