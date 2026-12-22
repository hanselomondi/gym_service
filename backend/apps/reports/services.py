"""The numbers on a gym's admin dashboard. Read-only; everything is in gym time.

Definitions (agreed with the product owner, 2026-12):
* **Sign-up**: a member's first paid payment in the gym (by the membership holder; voided
  payments don't count). Onboarded people who haven't paid aren't sign-ups yet.
* **Active membership**: a membership with a paid period covering the day. Counted from
  the periods, so it is right even before the nightly expiry job has run. A family
  membership counts once; `people` counts everyone it covers that day.
* **Revenue**: paid payments by the day they were paid.

Runs inside the request's tenant context, so every query is the current gym's.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from django.db.models import Count, F, Min
from django.utils import timezone

from apps.inventory.models import Equipment, EquipmentState, StockItem
from apps.payments.models import MONEY_IN_STATES, Payment, PaymentMethod, PaymentPurpose, PaymentState
from apps.subscriptions.models import PlanCategory, Seat, Subscription, SubscriptionPeriod, SubscriptionState
from apps.subscriptions.services import add_months, gym_today
from apps.tenancy.models import Gym
from apps.visits import services as visits

MONTHS_SHOWN = 12
WEEKS_SHOWN = 12
EXPIRING_WITHIN_DAYS = 7
# A phone prompt still unanswered after this long is worth a look.
PROMPT_STUCK_AFTER = timedelta(minutes=3)


@dataclass(frozen=True)
class Bucket:
    start: date  # first day of the week, month or year
    count: int


@dataclass(frozen=True)
class RevenueMonth:
    month: date  # first day of the month
    mpesa_kes: int
    cash_kes: int


@dataclass(frozen=True)
class PlanSegment:
    category: str
    name: str
    memberships: int
    people: int


@dataclass(frozen=True)
class Attention:
    visits_waiting: int
    visits_waiting_over_a_day: int
    prompts_stuck: int
    expiring_soon: int
    refunds_to_send: int
    equipment_out_of_service: int
    stock_to_reorder: int


@dataclass(frozen=True)
class Dashboard:
    today: date
    signups_total: int
    signups_this_month: int
    signups_by_week: list[Bucket]
    signups_by_month: list[Bucket]
    signups_by_year: list[Bucket]
    active_total: int
    active_a_month_ago: int
    active_by_plan: list[PlanSegment]
    revenue_by_month: list[RevenueMonth]
    expiring_soon: int
    visits_came_last_30_days: int
    visits_joined_last_30_days: int
    attention: Attention


def dashboard(gym: Gym) -> Dashboard:
    tz = ZoneInfo(gym.timezone)
    today = gym_today(gym)
    this_month = today.replace(day=1)
    signups = _signup_days(tz)
    active_today = _active_on(today)
    visit_counts = visits.summary()
    expiring = _expiring(today)
    return Dashboard(
        today=today,
        signups_total=len(signups),
        signups_this_month=sum(1 for d in signups if d >= this_month),
        signups_by_week=_by_week(signups, today),
        signups_by_month=_by_month(signups, this_month),
        signups_by_year=_by_year(signups, today),
        active_total=len(active_today),
        active_a_month_ago=len(_active_on(add_months(today, -1))),
        active_by_plan=_segments(active_today),
        revenue_by_month=_revenue(tz, this_month),
        expiring_soon=expiring,
        visits_came_last_30_days=visit_counts.came_last_30_days,
        visits_joined_last_30_days=visit_counts.joined_after_visit_last_30_days,
        attention=Attention(
            visits_waiting=visit_counts.new,
            visits_waiting_over_a_day=visit_counts.waiting_over_a_day,
            prompts_stuck=Payment.objects.filter(
                state=PaymentState.PENDING, created_at__lt=timezone.now() - PROMPT_STUCK_AFTER
            ).count(),
            expiring_soon=expiring,
            refunds_to_send=Payment.objects.filter(state=PaymentState.REFUND_DUE).count(),
            equipment_out_of_service=Equipment.objects.filter(state=EquipmentState.UNDER_MAINTENANCE).count(),
            stock_to_reorder=StockItem.objects.filter(is_active=True, on_hand__lt=F("reorder_level")).count(),
        ),
    )


# --- Sign-ups ---------------------------------------------------------------------------


def _signup_days(tz: ZoneInfo) -> list[date]:
    """The day of each holder's first paid membership payment."""
    firsts = (
        Payment.objects.filter(purpose=PaymentPurpose.MEMBERSHIP, state=PaymentState.PAID, paid_at__isnull=False)
        .values("subscription__holder")
        .annotate(first=Min("paid_at"))
        .values_list("first", flat=True)
    )
    return sorted(moment.astimezone(tz).date() for moment in firsts)


def _by_week(days: list[date], today: date) -> list[Bucket]:
    this_week = today - timedelta(days=today.weekday())  # Monday
    starts = [this_week - timedelta(weeks=n) for n in range(WEEKS_SHOWN - 1, -1, -1)]
    counts = Counter(d - timedelta(days=d.weekday()) for d in days)
    return [Bucket(start, counts[start]) for start in starts]


def _by_month(days: list[date], this_month: date) -> list[Bucket]:
    starts = [add_months(this_month, -n) for n in range(MONTHS_SHOWN - 1, -1, -1)]
    counts = Counter(d.replace(day=1) for d in days)
    return [Bucket(start, counts[start]) for start in starts]


def _by_year(days: list[date], today: date) -> list[Bucket]:
    first_year = days[0].year if days else today.year
    counts = Counter(d.year for d in days)
    return [Bucket(date(year, 1, 1), counts[year]) for year in range(first_year, today.year + 1)]


# --- Memberships ------------------------------------------------------------------------


def _active_on(day: date) -> list[SubscriptionPeriod]:
    """The period covering `day` of each membership that has one."""
    return list(
        SubscriptionPeriod.objects.filter(starts_on__lte=day, ends_on__gte=day)
        .exclude(subscription__state=SubscriptionState.CANCELLED)
        .select_related("plan")
        .order_by("subscription_id", "-starts_on")
        .distinct("subscription_id")
    )


def _segments(periods: list[SubscriptionPeriod]) -> list[PlanSegment]:
    seats = dict(
        Seat.objects.filter(period__in=periods).values_list("period").annotate(n=Count("pk")).values_list("period", "n")
    )
    memberships: Counter[str] = Counter()
    people: Counter[str] = Counter()
    for period in periods:
        memberships[period.plan.category] += 1
        people[period.plan.category] += seats.get(period.pk, 0) or 1
    return [
        PlanSegment(category, str(label), memberships[category], people[category])
        for category, label in PlanCategory.choices
        if memberships[category]
    ]


def _expiring(today: date) -> int:
    """Memberships whose paid time runs out within EXPIRING_WITHIN_DAYS (and isn't renewed yet)."""
    return (
        Subscription.objects.filter(ends_on__gte=today, ends_on__lt=today + timedelta(days=EXPIRING_WITHIN_DAYS))
        .exclude(state=SubscriptionState.CANCELLED)
        .count()
    )


# --- Money ------------------------------------------------------------------------------


def _revenue(tz: ZoneInfo, this_month: date) -> list[RevenueMonth]:
    first = add_months(this_month, -(MONTHS_SHOWN - 1))
    since = datetime.combine(first, datetime.min.time(), tzinfo=tz)
    rows = Payment.objects.filter(state__in=MONEY_IN_STATES, paid_at__gte=since).values_list(
        "paid_at", "method", "amount_kes"
    )
    mpesa: Counter[date] = Counter()
    cash: Counter[date] = Counter()
    for paid_at, method, amount in rows:
        month = paid_at.astimezone(tz).date().replace(day=1)
        (cash if method == PaymentMethod.CASH else mpesa)[month] += amount
    months = [add_months(this_month, -n) for n in range(MONTHS_SHOWN - 1, -1, -1)]
    return [RevenueMonth(m, mpesa[m], cash[m]) for m in months]
