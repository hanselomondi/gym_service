"""Money the gym spends: rent, salaries, repairs, supplies.

An **Expense** is one amount paid on one day. Most are entered by an admin; some come from
inventory (a repair's cost, stock bought, equipment bought), and say so in `source`.
"""

from __future__ import annotations

from django.conf import settings
from django.db import models
from simple_history.models import HistoricalRecords

from apps.core.models import TenantScopedModel


class ExpenseCategory(models.TextChoices):
    RENT = "rent", "Rent"
    SALARIES = "salaries", "Salaries"
    UTILITIES = "utilities", "Utilities"
    REPAIRS = "repairs", "Repairs"
    SUPPLIES = "supplies", "Supplies"
    EQUIPMENT = "equipment", "Equipment"
    MARKETING = "marketing", "Marketing"
    OTHER = "other", "Other"


class ExpenseMethod(models.TextChoices):
    MPESA = "mpesa", "M-Pesa"
    CASH = "cash", "Cash"
    BANK = "bank", "Bank transfer"
    CARD = "card", "Card"
    OTHER = "other", "Other"


class ExpenseSource(models.TextChoices):
    MANUAL = "manual", "Entered"
    REPAIR = "repair", "Repair"
    STOCK = "stock", "Stock bought"
    PURCHASE = "purchase", "Equipment bought"


class Expense(TenantScopedModel):
    spent_on = models.DateField(help_text="The day it was paid, in the gym's time.")
    amount_kes = models.PositiveIntegerField()
    category = models.CharField(max_length=20, choices=ExpenseCategory.choices)
    description = models.CharField(max_length=200)
    method = models.CharField(max_length=10, choices=ExpenseMethod.choices)
    source = models.CharField(max_length=10, choices=ExpenseSource.choices, default=ExpenseSource.MANUAL)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    history = HistoricalRecords()

    class Meta:
        ordering = ["-spent_on", "-created_at"]
        constraints = [
            models.CheckConstraint(condition=models.Q(amount_kes__gt=0), name="expense_amount_positive"),
            models.CheckConstraint(
                condition=models.Q(category__in=ExpenseCategory.values), name="expense_category_valid"
            ),
            models.CheckConstraint(condition=models.Q(method__in=ExpenseMethod.values), name="expense_method_valid"),
            models.CheckConstraint(condition=models.Q(source__in=ExpenseSource.values), name="expense_source_valid"),
        ]
        indexes = [models.Index(fields=["gym", "spent_on"])]

    def __str__(self) -> str:
        return f"{self.description} KES {self.amount_kes} {self.spent_on:%Y-%m-%d}"
