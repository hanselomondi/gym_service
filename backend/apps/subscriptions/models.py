"""Plans a gym sells, and the subscriptions people hold on them.

A **Subscription** is long-lived: one per person (the holder) per gym while it is open.
Each paid term is an immutable **SubscriptionPeriod** with a snapshot of the plan and
price it was bought at, so price changes, plan changes and student graduation become
history instead of edits. A period's **Seats** say who may use it (the holder and, on
family plans, dependants), so seats are fixed for the term by construction.

Payments (`apps.payments`) create periods through `services.add_period`. Nothing else does.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from django.conf import settings
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django_fsm import ConcurrentTransitionMixin, FSMField, transition
from simple_history.models import HistoricalRecords

from apps.core.fsm import requires_role
from apps.core.models import TenantScopedModel
from apps.tenancy.models import Role

_admin = requires_role(Role.ADMIN)


def _system_only(instance: Any, user: Any) -> bool:
    """For transitions that only payments or the daily job run (via services), never a person.

    Keeps them out of `available_transitions` and refuses them at the generic endpoint.
    """
    return False


# --- Choices ----------------------------------------------------------------------------


class PlanCategory(models.TextChoices):
    """What kind of plan it is. Reports group active subscriptions by this."""

    STANDARD = "standard", "Standard"
    STUDENT = "student", "Student"
    FAMILY = "family", "Family"
    CORPORATE = "corporate", "Corporate"
    OTHER = "other", "Other"


class DurationUnit(models.TextChoices):
    DAY = "day", "Day"
    WEEK = "week", "Week"
    MONTH = "month", "Month"


class PlanEligibility(models.TextChoices):
    """Who may buy a plan."""

    NONE = "", "Anyone"
    STUDENT = "student", "Students and under-age-limit"


class PlanState(models.TextChoices):
    ACTIVE = "active", "Active"
    RETIRED = "retired", "Retired"


class EligibilityRule(models.TextChoices):
    STUDENT_ID = "student_id", "Student ID"
    AGE_UNDER = "age_under", "Under the age limit (national ID or passport)"


class EligibilityState(models.TextChoices):
    VERIFIED = "verified", "Verified"
    REVOKED = "revoked", "Revoked"


class SubscriptionState(models.TextChoices):
    PENDING_PAYMENT = "pending_payment", "Pending payment"
    ACTIVE = "active", "Active"
    EXPIRED = "expired", "Expired"
    SUSPENDED = "suspended", "Suspended"
    CANCELLED = "cancelled", "Cancelled"


OPEN_SUBSCRIPTION_STATES = [
    SubscriptionState.PENDING_PAYMENT,
    SubscriptionState.ACTIVE,
    SubscriptionState.EXPIRED,
    SubscriptionState.SUSPENDED,
]


class DependantState(models.TextChoices):
    ACTIVE = "active", "Active"
    REMOVED = "removed", "Removed"


# --- Plans ------------------------------------------------------------------------------


def _plan_replacement_ready(plan: Any) -> bool:
    """Transition condition for `Plan.retire` (django-fsm passes the instance)."""
    return plan.replacement_ready()


class Plan(ConcurrentTransitionMixin, TenantScopedModel):
    """Something a gym sells: a duration, a price and how many people it covers.

        active --retire--> retired --reinstate--> active

    A retired plan can't be given to anyone new and disappears from the public site.
    People already on it move to `replaced_by` at their next renewal.
    """

    name = models.CharField(max_length=80)
    description = models.CharField(max_length=300, blank=True)
    category = models.CharField(max_length=20, choices=PlanCategory.choices, default=PlanCategory.STANDARD)
    duration_count = models.PositiveSmallIntegerField(validators=[MinValueValidator(1)])
    duration_unit = models.CharField(max_length=10, choices=DurationUnit.choices, default=DurationUnit.MONTH)
    price_kes = models.PositiveIntegerField(help_text="Whole Kenyan shillings. Changes apply to future periods only.")
    max_seats = models.PositiveSmallIntegerField(
        default=1, validators=[MinValueValidator(1)], help_text="People covered, the holder included."
    )
    eligibility = models.CharField(
        max_length=20, choices=PlanEligibility.choices, default=PlanEligibility.NONE, blank=True
    )
    graduates_to = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        help_text="Where people go at renewal once they are no longer eligible. Required with an eligibility.",
    )
    is_public = models.BooleanField(default=True, help_text="Shown on the gym's public site.")
    replaced_by = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="+", help_text="Set when retired."
    )
    state = FSMField(default=PlanState.ACTIVE, choices=PlanState.choices, protected=True)

    history = HistoricalRecords()

    class Meta:
        ordering = ["price_kes", "name"]
        constraints = [
            models.UniqueConstraint(fields=["gym", "name"], name="uniq_plan_name_per_gym"),
            models.CheckConstraint(
                condition=models.Q(eligibility="") | models.Q(graduates_to__isnull=False),
                name="plan_eligibility_needs_graduation",
            ),
            models.CheckConstraint(condition=models.Q(state__in=PlanState.values), name="plan_state_valid"),
        ]

    def __str__(self) -> str:
        return self.name

    @property
    def is_active(self) -> bool:
        return self.state == PlanState.ACTIVE

    def snapshot(self) -> dict[str, Any]:
        """What a period records about the plan it was bought on."""
        return {
            "id": str(self.pk),
            "name": self.name,
            "category": self.category,
            "duration_count": self.duration_count,
            "duration_unit": self.duration_unit,
            "price_kes": self.price_kes,
            "max_seats": self.max_seats,
        }

    def open_subscriptions(self) -> models.QuerySet[Subscription]:
        return Subscription.all_tenants.filter(plan=self, state__in=OPEN_SUBSCRIPTION_STATES)

    def replacement_ready(self) -> bool:
        """Retiring needs a replacement when people are on the plan (they move to it at renewal)."""
        return self.replaced_by_id is not None or not self.open_subscriptions().exists()

    @transition(
        field=state,
        source=PlanState.ACTIVE,
        target=PlanState.RETIRED,
        permission=_admin,
        conditions=[_plan_replacement_ready],
    )
    def retire(self, *, by: object = None, reason: str = "") -> None:
        pass

    @transition(field=state, source=PlanState.RETIRED, target=PlanState.ACTIVE, permission=_admin)
    def reinstate(self, *, by: object = None, reason: str = "") -> None:
        # People who were due to move off it stay on it again.
        self.replaced_by = None


# --- Eligibility --------------------------------------------------------------------------


class Eligibility(ConcurrentTransitionMixin, TenantScopedModel):
    """Proof, checked in person by an admin, that someone may use a student plan.

        verified --revoke--> revoked        ("expired" is computed from valid_until)

    Data minimisation: the ID type and its last four characters only, never the full
    number or a scan.
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="eligibilities")
    rule = models.CharField(max_length=20, choices=EligibilityRule.choices)
    id_type = models.CharField(max_length=40, help_text="e.g. University of Nairobi student ID, national ID")
    id_last4 = models.CharField(
        max_length=4, validators=[RegexValidator(r"^[A-Za-z0-9]{1,4}$", "Up to 4 letters or digits.")]
    )
    date_of_birth = models.DateField(null=True, blank=True, help_text="For the age rule.")
    valid_until = models.DateField()
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+", editable=False
    )
    state = FSMField(default=EligibilityState.VERIFIED, choices=EligibilityState.choices, protected=True)

    history = HistoricalRecords()

    class Meta:
        ordering = ["-valid_until"]
        verbose_name_plural = "eligibilities"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(state__in=EligibilityState.values), name="eligibility_state_valid"
            ),
            models.CheckConstraint(
                condition=~models.Q(rule=EligibilityRule.AGE_UNDER) | models.Q(date_of_birth__isnull=False),
                name="eligibility_age_needs_dob",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user} {self.rule} until {self.valid_until}"

    def is_valid_on(self, day: date) -> bool:
        return self.state == EligibilityState.VERIFIED and self.valid_until >= day

    @transition(field=state, source=EligibilityState.VERIFIED, target=EligibilityState.REVOKED, permission=_admin)
    def revoke(self, *, by: object = None, reason: str = "") -> None:
        pass


# --- Subscriptions ------------------------------------------------------------------------


class Subscription(ConcurrentTransitionMixin, TenantScopedModel):
    """A person's (the holder's) ongoing subscription at one gym.

        pending_payment --start--> active --expire--> expired --renew--> active
        active --suspend--> suspended --reinstate--> active
        active, expired --unpay--> pending_payment   (its only payment was voided)
        any open state --cancel--> cancelled

    `start`, `renew`, `expire` and `unpay` run only from services (payments or the daily job).
    `plan` is the plan the *next* period will use; what was paid for lives on each period.
    """

    holder = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="subscriptions")
    plan = models.ForeignKey(Plan, on_delete=models.PROTECT, related_name="subscriptions")
    holder_uses_seat = models.BooleanField(
        default=True, help_text="On family plans the holder can give their seat to a dependant."
    )
    ends_on = models.DateField(null=True, blank=True, help_text="Last day of the latest paid period, inclusive.")
    state = FSMField(default=SubscriptionState.PENDING_PAYMENT, choices=SubscriptionState.choices, protected=True)

    history = HistoricalRecords()

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["gym", "holder"],
                condition=~models.Q(state=SubscriptionState.CANCELLED),
                name="uniq_open_subscription_per_holder",
            ),
            models.CheckConstraint(
                condition=models.Q(state__in=SubscriptionState.values), name="subscription_state_valid"
            ),
        ]
        indexes = [models.Index(fields=["gym", "state", "ends_on"])]

    def __str__(self) -> str:
        return f"{self.holder} on {self.plan} ({self.state})"

    @transition(
        field=state, source=SubscriptionState.PENDING_PAYMENT, target=SubscriptionState.ACTIVE, permission=_system_only
    )
    def start(self, *, by: object = None, reason: str = "") -> None:
        pass

    @transition(field=state, source=SubscriptionState.EXPIRED, target=SubscriptionState.ACTIVE, permission=_system_only)
    def renew(self, *, by: object = None, reason: str = "") -> None:
        pass

    @transition(field=state, source=SubscriptionState.ACTIVE, target=SubscriptionState.EXPIRED, permission=_system_only)
    def expire(self, *, by: object = None, reason: str = "") -> None:
        pass

    @transition(
        field=state,
        source=[SubscriptionState.ACTIVE, SubscriptionState.EXPIRED],
        target=SubscriptionState.PENDING_PAYMENT,
        permission=_system_only,
    )
    def unpay(self, *, by: object = None, reason: str = "") -> None:
        pass

    @transition(field=state, source=SubscriptionState.ACTIVE, target=SubscriptionState.SUSPENDED, permission=_admin)
    def suspend(self, *, by: object = None, reason: str = "") -> None:
        pass

    @transition(field=state, source=SubscriptionState.SUSPENDED, target=SubscriptionState.ACTIVE, permission=_admin)
    def reinstate(self, *, by: object = None, reason: str = "") -> None:
        pass

    @transition(field=state, source=OPEN_SUBSCRIPTION_STATES, target=SubscriptionState.CANCELLED, permission=_admin)
    def cancel(self, *, by: object = None, reason: str = "") -> None:
        pass


class Dependant(ConcurrentTransitionMixin, TenantScopedModel):
    """Someone on a family subscription who only needs door access: no login, no app.

        active --remove--> removed

    Changes take effect from the next period: seats are copied when a period is created.
    """

    subscription = models.ForeignKey(Subscription, on_delete=models.PROTECT, related_name="dependants")
    first_name = models.CharField(max_length=150)
    last_name = models.CharField(max_length=150)
    phone_number = models.CharField(max_length=20, blank=True, help_text="E.164, optional")
    date_of_birth = models.DateField(null=True, blank=True)
    state = FSMField(default=DependantState.ACTIVE, choices=DependantState.choices, protected=True)

    history = HistoricalRecords()

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.CheckConstraint(condition=models.Q(state__in=DependantState.values), name="dependant_state_valid"),
        ]

    def __str__(self) -> str:
        return self.full_name

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    @transition(field=state, source=DependantState.ACTIVE, target=DependantState.REMOVED, permission=_admin)
    def remove(self, *, by: object = None, reason: str = "") -> None:
        pass


class SubscriptionPeriod(TenantScopedModel):
    """One paid term. Created by `services.add_period` and never edited; removed only when
    the payment that bought it is voided (the history keeps it)."""

    subscription = models.ForeignKey(Subscription, on_delete=models.PROTECT, related_name="periods")
    payment = models.ForeignKey(
        "payments.Payment",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="periods",
        help_text="The payment that bought it. Empty only for demo data.",
    )
    starts_on = models.DateField()
    ends_on = models.DateField(help_text="Inclusive: access lasts until the end of this day, gym time.")
    plan = models.ForeignKey(Plan, on_delete=models.PROTECT, related_name="+")
    plan_snapshot = models.JSONField(help_text="The plan as it was when this period was bought.")
    price_kes = models.PositiveIntegerField()

    history = HistoricalRecords()

    class Meta:
        ordering = ["-starts_on"]
        constraints = [
            models.CheckConstraint(condition=models.Q(ends_on__gte=models.F("starts_on")), name="period_dates_ordered"),
        ]

    def __str__(self) -> str:
        return f"{self.subscription_id}: {self.starts_on} – {self.ends_on}"


class Seat(TenantScopedModel):
    """A person covered by one period: the holder or a dependant, never both."""

    period = models.ForeignKey(SubscriptionPeriod, on_delete=models.PROTECT, related_name="seats")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    dependant = models.ForeignKey(Dependant, null=True, blank=True, on_delete=models.PROTECT, related_name="seats")

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(user__isnull=False, dependant__isnull=True)
                    | models.Q(user__isnull=True, dependant__isnull=False)
                ),
                name="seat_is_user_xor_dependant",
            ),
            models.UniqueConstraint(fields=["period", "user"], name="uniq_seat_user_per_period"),
            models.UniqueConstraint(fields=["period", "dependant"], name="uniq_seat_dependant_per_period"),
        ]

    def __str__(self) -> str:
        return f"seat {self.user_id or self.dependant_id} in {self.period_id}"
