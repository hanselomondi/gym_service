"""The rules for plans and subscriptions. Views and jobs call these; models only hold state.

Dates are calendar dates in the gym's timezone. A period's `ends_on` is inclusive: access
lasts until the end of that day, and there is no grace period.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import status

from apps.core import tenant_context
from apps.core.api.errors import ProblemError
from apps.tenancy.models import Gym, GymMembership

from .models import (
    OPEN_SUBSCRIPTION_STATES,
    Dependant,
    DependantState,
    DurationUnit,
    Eligibility,
    EligibilityRule,
    Plan,
    PlanEligibility,
    PlanState,
    Seat,
    Subscription,
    SubscriptionPeriod,
    SubscriptionState,
)

STUDENT_ID_DEFAULT_MONTHS = 12

# --- Errors (RFC 9457 problem types) ---------------------------------------------------


class PlanRetired(ProblemError):
    status_code = status.HTTP_409_CONFLICT
    code = "plan-retired"
    title = "Plan retired"
    default_detail = "This plan has been retired. Choose an active plan."


class PlanRulesBroken(ProblemError):
    status_code = status.HTTP_400_BAD_REQUEST
    code = "invalid-plan"
    title = "The plan's settings don't fit together"
    default_detail = "Check the plan's eligibility and graduation plan."


class ReplacementRequired(ProblemError):
    status_code = status.HTTP_400_BAD_REQUEST
    code = "replacement-required"
    title = "Choose a replacement plan"
    default_detail = "People are on this plan. Choose the plan they move to at their next renewal."


class AlreadySubscribed(ProblemError):
    status_code = status.HTTP_409_CONFLICT
    code = "already-subscribed"
    title = "Already subscribed"
    default_detail = "This person already has a subscription here. Change its plan instead."


class NotEligible(ProblemError):
    status_code = status.HTTP_409_CONFLICT
    code = "not-eligible"
    title = "Not eligible for this plan"
    default_detail = "This plan needs a valid student ID or proof of age. Add one first."


class SeatsFull(ProblemError):
    status_code = status.HTTP_409_CONFLICT
    code = "seats-full"
    title = "No seats left"
    default_detail = "Every seat on this plan is taken. Remove someone or move to a bigger plan."


class NotAMember(ProblemError):
    status_code = status.HTTP_409_CONFLICT
    code = "not-a-member"
    title = "Not in this gym any more"
    default_detail = "This person has been deactivated. Reactivate them first."


class SubscriptionClosed(ProblemError):
    status_code = status.HTTP_409_CONFLICT
    code = "subscription-closed"
    title = "Subscription cancelled"
    default_detail = "This subscription has been cancelled. Start a new one instead."


# --- Dates -----------------------------------------------------------------------------


def gym_today(gym: Gym) -> date:
    return timezone.now().astimezone(ZoneInfo(gym.timezone)).date()


def add_months(day: date, months: int) -> date:
    """Same day of the month, `months` later; clamped to the month's last day (31 Jan + 1 → 28/29 Feb)."""
    month_index = day.month - 1 + months
    year, month = day.year + month_index // 12, month_index % 12 + 1
    return day.replace(year=year, month=month, day=min(day.day, calendar.monthrange(year, month)[1]))


def period_end(start: date, count: int, unit: str) -> date:
    """Last day (inclusive) of a period starting on `start`: joining 15 Jan for 1 month ends 14 Feb."""
    if unit == DurationUnit.MONTH:
        return add_months(start, count) - timedelta(days=1)
    days = count * (7 if unit == DurationUnit.WEEK else 1)
    return start + timedelta(days=days - 1)


def eligibility_valid_until(
    rule: str, *, today: date, card_expiry: date | None = None, date_of_birth: date | None = None, age_limit: int = 25
) -> date:
    """Until when proof counts.

    - Student ID: the card's expiry, or 12 months from today if the card has none.
    - Age: the day before the person turns `age_limit`, so graduation is known on day one.
    """
    if rule == EligibilityRule.AGE_UNDER:
        if date_of_birth is None:
            raise ValueError("The age rule needs a date of birth.")
        return add_months(date_of_birth, 12 * age_limit) - timedelta(days=1)
    return card_expiry or add_months(today, STUDENT_ID_DEFAULT_MONTHS)


# --- Plans -----------------------------------------------------------------------------


def check_plan_rules(*, plan: Plan | None, eligibility: str, graduates_to: Plan | None, max_seats: int) -> None:
    """Rules a plan must follow, checked on create and edit."""
    if eligibility and graduates_to is None:
        raise PlanRulesBroken("A plan with an eligibility needs a plan to move people to when they stop qualifying.")
    if graduates_to is not None:
        if plan is not None and graduates_to.pk == plan.pk:
            raise PlanRulesBroken("A plan can't graduate to itself.")
        if graduates_to.eligibility:
            raise PlanRulesBroken("The graduation plan must be open to anyone.")
        if not graduates_to.is_active:
            raise PlanRetired("The graduation plan has been retired.")
    if eligibility and max_seats > 1:
        raise PlanRulesBroken("Student plans cover one person.")


@transaction.atomic
def retire_plan(plan: Plan, *, by: Any, replacement: Plan | None, reason: str = "") -> Plan:
    """Retire a plan. People on it move to `replacement` at their next renewal."""
    Plan.objects.select_for_update().filter(pk=plan.pk).get()  # lock, then work on the caller's object
    plan.refresh_from_db()
    if replacement is not None:
        if replacement.pk == plan.pk or not replacement.is_active:
            raise PlanRulesBroken("Choose a different, active plan as the replacement.")
        plan.replaced_by = replacement
    if not plan.replacement_ready():
        raise ReplacementRequired()
    plan.retire(by=by, reason=reason)
    plan.save()
    return plan


# --- Eligibility -------------------------------------------------------------------------


def valid_eligibility(user: Any, on: date) -> Eligibility | None:
    """The person's eligibility proof that is valid on `on`, the longest-lasting first."""
    return Eligibility.objects.filter(user=user, state="verified", valid_until__gte=on).order_by("-valid_until").first()


# --- Renewal plan ------------------------------------------------------------------------


@dataclass(frozen=True)
class RenewalPlan:
    plan: Plan
    reason: Literal["same", "chosen", "replaced", "graduated"]


def _follow_replacements(plan: Plan) -> Plan:
    seen = {plan.pk}
    while plan.state == PlanState.RETIRED and plan.replaced_by_id is not None:
        plan = plan.replaced_by  # type: ignore[assignment]
        if plan.pk in seen:  # a cycle would be a data error; stop rather than loop
            break
        seen.add(plan.pk)
    return plan


def resolve_renewal_plan(sub: Subscription, on: date) -> RenewalPlan:
    """The plan the next period uses.

    1. A retired plan is followed to its replacement.
    2. A student plan whose holder has no valid proof on `on` becomes its graduation plan.
    """
    plan = _follow_replacements(sub.plan)
    reason: Literal["same", "chosen", "replaced", "graduated"] = "same" if plan.pk == sub.plan_id else "replaced"
    if plan.eligibility == PlanEligibility.STUDENT and valid_eligibility(sub.holder, on) is None:
        plan = _follow_replacements(plan.graduates_to)  # type: ignore[arg-type]
        reason = "graduated"
    return RenewalPlan(plan, reason)


# --- Subscriptions ------------------------------------------------------------------------


def check_can_use(plan: Plan, holder: Any, on: date) -> None:
    if not plan.is_active:
        raise PlanRetired()
    if plan.eligibility and valid_eligibility(holder, on) is None:
        raise NotEligible()


@transaction.atomic
def subscribe(*, gym: Gym, by: Any, member: GymMembership, plan: Plan, holder_uses_seat: bool = True) -> Subscription:
    """Put someone on a plan. The subscription waits in `pending_payment` until paid (1c)."""
    # Invited people count: they're often put on a plan and pay at the desk before they
    # have opened their set-password link. Deactivated people don't.
    if member.state == GymMembership.State.DEACTIVATED:
        raise NotAMember()
    check_can_use(plan, member.user, gym_today(gym))
    if not holder_uses_seat and plan.max_seats < 2:
        raise PlanRulesBroken("On a one-person plan the holder uses the seat.")
    if Subscription.objects.filter(holder=member.user, state__in=OPEN_SUBSCRIPTION_STATES).exists():
        raise AlreadySubscribed()
    try:
        with transaction.atomic():
            return Subscription.objects.create(
                gym=gym, holder=member.user, plan=plan, holder_uses_seat=holder_uses_seat
            )
    except IntegrityError as exc:  # two admins at once
        raise AlreadySubscribed() from exc


def ensure_open(sub: Subscription) -> None:
    if sub.state == SubscriptionState.CANCELLED:
        raise SubscriptionClosed()


def seats_used(sub: Subscription, *, holder_uses_seat: bool | None = None) -> int:
    uses = sub.holder_uses_seat if holder_uses_seat is None else holder_uses_seat
    return int(uses) + sub.dependants.filter(state=DependantState.ACTIVE).count()


@transaction.atomic
def change_plan(sub: Subscription, *, by: Any, plan: Plan, reason: str = "") -> Subscription:
    """Move someone to another plan from their next renewal. The current period is unchanged."""
    sub = Subscription.objects.select_for_update().get(pk=sub.pk)
    ensure_open(sub)
    check_can_use(plan, sub.holder, gym_today(sub.gym))
    if seats_used(sub) > plan.max_seats:
        raise SeatsFull(f"{plan.name} covers {plan.max_seats}; remove dependants first.")
    sub.plan = plan
    sub._change_reason = reason or "Plan changed"  # type: ignore[attr-defined]  # simple_history
    sub.save()
    return sub


@transaction.atomic
def add_dependant(sub: Subscription, *, by: Any, first_name: str, last_name: str, **details: Any) -> Dependant:
    """Add someone to a family subscription. They get a seat from the next period."""
    sub = Subscription.objects.select_for_update().get(pk=sub.pk)
    ensure_open(sub)
    if seats_used(sub) + 1 > sub.plan.max_seats:
        raise SeatsFull()
    return Dependant.objects.create(
        gym=sub.gym, subscription=sub, first_name=first_name, last_name=last_name, **details
    )


# --- Periods ---------------------------------------------------------------------------


def next_period_start(sub: Subscription, today: date) -> date:
    """The later of today and the day after the current period ends: paying early never loses days."""
    if sub.ends_on is None or sub.ends_on < today:
        return today
    return sub.ends_on + timedelta(days=1)


@transaction.atomic
def add_period(
    sub: Subscription,
    *,
    by: Any = None,
    today: date | None = None,
    reason: str = "",
    plan: Plan | None = None,
    price_kes: int | None = None,
    payment: Any = None,
) -> SubscriptionPeriod:
    """Create the next paid term. Called by payments once money has arrived.

    Without `plan`, resolves the renewal plan (replacement or graduation). A payment passes
    the plan and price the payer chose and paid, already checked by `payments.services`.
    Snapshots the plan, copies the seats (the holder if they use one, then active dependants
    in the order added, up to the plan's seats) and starts or renews the subscription.
    """
    sub = Subscription.objects.select_for_update().select_related("plan", "holder", "gym").get(pk=sub.pk)
    ensure_open(sub)
    today = today or gym_today(sub.gym)
    resolved = (
        RenewalPlan(plan, "same" if plan.pk == sub.plan_id else "chosen") if plan else resolve_renewal_plan(sub, today)
    )
    plan = resolved.plan

    starts_on = next_period_start(sub, today)
    period = SubscriptionPeriod.objects.create(
        gym=sub.gym,
        subscription=sub,
        starts_on=starts_on,
        ends_on=period_end(starts_on, plan.duration_count, plan.duration_unit),
        plan=plan,
        plan_snapshot=plan.snapshot(),
        price_kes=plan.price_kes if price_kes is None else price_kes,
        payment=payment,
    )

    seats_left = plan.max_seats
    holder_uses_seat = sub.holder_uses_seat or plan.max_seats == 1
    if holder_uses_seat:
        Seat.objects.create(gym=sub.gym, period=period, user=sub.holder)
        seats_left -= 1
    for dependant in sub.dependants.filter(state=DependantState.ACTIVE)[: max(seats_left, 0)]:
        Seat.objects.create(gym=sub.gym, period=period, dependant=dependant)

    sub.plan = plan
    sub.holder_uses_seat = holder_uses_seat
    sub.ends_on = period.ends_on
    note = (
        reason
        or {
            "same": "",
            "chosen": f"Paid for {plan.name}",
            "replaced": "Plan retired; moved to replacement",
            "graduated": "Graduated",
        }[resolved.reason]
    )
    if sub.state == SubscriptionState.PENDING_PAYMENT:
        sub.start(by=by, reason=note or "First period")
    elif sub.state == SubscriptionState.EXPIRED:
        sub.renew(by=by, reason=note or "Renewed")
    sub.save()
    return period


# --- Expiry and access ---------------------------------------------------------------------


def expire_due(gym: Gym, today: date | None = None) -> int:
    """Mark active subscriptions whose last day has passed as expired. Safe to run repeatedly."""
    today = today or gym_today(gym)
    count = 0
    with tenant_context.use_gym(gym):
        due = Subscription.objects.filter(state=SubscriptionState.ACTIVE, ends_on__lt=today).values_list(
            "pk", flat=True
        )
        for pk in list(due):
            with transaction.atomic():
                sub = Subscription.objects.select_for_update().get(pk=pk)
                if sub.state == SubscriptionState.ACTIVE and sub.ends_on and sub.ends_on < today:
                    sub.expire(reason="Period ended")
                    sub.save()
                    count += 1
    return count


def has_access(*, gym: Gym, on: date, user: Any = None, dependant: Dependant | None = None) -> bool:
    """Whether a person may enter on `on`: a seat in a period covering that day, on a
    subscription that isn't suspended or cancelled. For the door sync (Phase 4)."""
    seats = Seat.all_tenants.filter(
        gym=gym,
        period__starts_on__lte=on,
        period__ends_on__gte=on,
        period__subscription__state__in=[SubscriptionState.ACTIVE, SubscriptionState.EXPIRED],
    )
    if user is not None:
        return seats.filter(user=user).exists()
    if dependant is not None:
        return seats.filter(dependant=dependant, dependant__state=DependantState.ACTIVE).exists()
    return False


def subscription_of(user: Any) -> Subscription | None:
    """The signed-in person's open subscription in the current gym, if any."""
    return (
        Subscription.objects.filter(holder=user, state__in=OPEN_SUBSCRIPTION_STATES)
        .select_related("plan", "plan__graduates_to", "plan__replaced_by")
        .first()
    )
