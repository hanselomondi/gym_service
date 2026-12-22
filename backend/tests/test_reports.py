"""The admin dashboard: sign-ups, active memberships, revenue and what needs attention."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from django.utils import timezone

from apps.core import tenant_context
from apps.inventory.models import Equipment, EquipmentState
from apps.payments.models import PaymentMethod, PaymentState
from apps.subscriptions.models import PlanCategory, Seat, SubscriptionPeriod, SubscriptionState
from apps.subscriptions.services import add_months, gym_today
from apps.tenancy.models import Role
from apps.visits.models import VisitState

from .factories import (
    DependantFactory,
    EquipmentFactory,
    GymMembershipFactory,
    PaymentFactory,
    PlanFactory,
    StockItemFactory,
    SubscriptionFactory,
    VisitRequestFactory,
)

pytestmark = pytest.mark.django_db


@pytest.fixture
def dashboard(gym_a, admin_a, client_for):
    def get():
        res = client_for(admin_a, gym_a).get("/api/v1/dashboard/")
        assert res.status_code == 200, res.content
        return res.json()

    return get


def at_noon(day):
    """Noon in Nairobi on `day` (09:00 UTC), safely inside that day in gym time."""
    return datetime(day.year, day.month, day.day, 9, tzinfo=UTC)


def period(sub, *, starts_on, ends_on, plan=None):
    with tenant_context.use_gym(sub.gym):
        return SubscriptionPeriod.objects.create(
            gym=sub.gym,
            subscription=sub,
            starts_on=starts_on,
            ends_on=ends_on,
            plan=plan or sub.plan,
            plan_snapshot={},
            price_kes=3500,
        )


def test_only_admins_see_the_dashboard(gym_a, client_for):
    for role in (Role.CLIENT, Role.STAFF, Role.INSTRUCTOR):
        user = GymMembershipFactory(gym=gym_a, role=role).user
        assert client_for(user, gym_a).get("/api/v1/dashboard/").status_code == 403


def test_another_gyms_admin_gets_404(gym_b, admin_a, client_for):
    assert client_for(admin_a, gym_b).get("/api/v1/dashboard/").status_code == 404


def test_an_empty_gym_has_zeros(dashboard, gym_a):
    data = dashboard()

    assert data["today"] == str(gym_today(gym_a))
    assert data["signups_total"] == 0
    assert len(data["signups_by_week"]) == 12
    assert len(data["signups_by_month"]) == 12
    assert data["signups_by_year"] == [{"start": f"{gym_today(gym_a).year}-01-01", "count": 0}]
    assert data["active_by_plan"] == []
    assert {m["mpesa_kes"] + m["cash_kes"] for m in data["revenue_by_month"]} == {0}


def test_a_sign_up_is_a_members_first_paid_payment(dashboard, gym_a):
    today = gym_today(gym_a)
    last_month = add_months(today.replace(day=1), -1)
    sub = SubscriptionFactory(gym=gym_a)
    PaymentFactory(gym=gym_a, subscription=sub, paid_at=at_noon(last_month))
    PaymentFactory(gym=gym_a, subscription=sub, paid_at=at_noon(today))  # a renewal, not a sign-up
    PaymentFactory(gym=gym_a, paid_at=at_noon(today))  # someone new this month
    PaymentFactory(gym=gym_a, state=PaymentState.PENDING, paid_at=None)  # hasn't paid
    PaymentFactory(gym=gym_a, state=PaymentState.VOIDED, paid_at=at_noon(today))  # voided
    SubscriptionFactory(gym=gym_a)  # onboarded, never paid

    data = dashboard()

    assert data["signups_total"] == 2
    assert data["signups_this_month"] == 1
    months = {m["start"]: m["count"] for m in data["signups_by_month"]}
    assert months[str(last_month)] == 1
    assert months[str(today.replace(day=1))] == 1
    assert data["signups_by_month"][-1]["start"] == str(today.replace(day=1))
    this_week = today - timedelta(days=today.weekday())
    assert data["signups_by_week"][-1] == {"start": str(this_week), "count": 1}


def test_sign_ups_by_year_start_at_the_first_one(dashboard, gym_a):
    today = gym_today(gym_a)
    two_years_ago = today.replace(year=today.year - 2, day=1)
    PaymentFactory(gym=gym_a, paid_at=at_noon(two_years_ago))

    years = dashboard()["signups_by_year"]

    assert [y["start"][:4] for y in years] == [str(today.year - 2), str(today.year - 1), str(today.year)]
    assert [y["count"] for y in years] == [1, 0, 0]


def test_active_memberships_by_plan_count_families_once(dashboard, gym_a):
    today = gym_today(gym_a)
    standard = PlanFactory(gym=gym_a, category=PlanCategory.STANDARD)
    family = PlanFactory(gym=gym_a, category=PlanCategory.FAMILY)
    solo = SubscriptionFactory(gym=gym_a, plan=standard)
    period(solo, starts_on=today - timedelta(days=40), ends_on=today + timedelta(days=5))
    fam = SubscriptionFactory(gym=gym_a, plan=family)
    covering = period(fam, starts_on=today - timedelta(days=3), ends_on=today + timedelta(days=27))
    with tenant_context.use_gym(gym_a):
        Seat.objects.create(gym=gym_a, period=covering, user=fam.holder)
        for _ in range(2):
            Seat.objects.create(gym=gym_a, period=covering, dependant=DependantFactory(gym=gym_a, subscription=fam))
    lapsed = SubscriptionFactory(gym=gym_a, plan=standard)
    period(lapsed, starts_on=today - timedelta(days=60), ends_on=today - timedelta(days=1))
    cancelled = SubscriptionFactory(gym=gym_a, plan=standard, state=SubscriptionState.CANCELLED)
    period(cancelled, starts_on=today, ends_on=today + timedelta(days=30))

    data = dashboard()

    assert data["active_total"] == 2
    assert data["active_a_month_ago"] == 2  # solo and the lapsed one
    assert data["active_by_plan"] == [
        {"category": "standard", "name": "Standard", "memberships": 1, "people": 1},
        {"category": "family", "name": "Family", "memberships": 1, "people": 3},
    ]


def test_revenue_splits_mpesa_and_cash_by_month(dashboard, gym_a):
    today = gym_today(gym_a)
    PaymentFactory(gym=gym_a, price_kes=3500, method=PaymentMethod.CASH, paid_at=at_noon(today))
    PaymentFactory(gym=gym_a, price_kes=2000, method=PaymentMethod.MPESA_PROMPT, paid_at=at_noon(today))
    PaymentFactory(gym=gym_a, price_kes=1000, method=PaymentMethod.MPESA_CODE, paid_at=at_noon(today))
    PaymentFactory(gym=gym_a, price_kes=9999, state=PaymentState.VOIDED, paid_at=at_noon(today))
    PaymentFactory(gym=gym_a, price_kes=500, paid_at=at_noon(add_months(today.replace(day=1), -12)))  # too old

    months = dashboard()["revenue_by_month"]

    assert months[-1] == {"month": str(today.replace(day=1)), "mpesa_kes": 3000, "cash_kes": 3500}
    assert sum(m["mpesa_kes"] + m["cash_kes"] for m in months) == 6500


def test_attention_and_expiring(dashboard, gym_a):
    today = gym_today(gym_a)
    SubscriptionFactory(gym=gym_a, ends_on=today + timedelta(days=3), state=SubscriptionState.ACTIVE)
    SubscriptionFactory(gym=gym_a, ends_on=today + timedelta(days=20), state=SubscriptionState.ACTIVE)
    SubscriptionFactory(gym=gym_a, ends_on=today - timedelta(days=1), state=SubscriptionState.EXPIRED)
    stuck = PaymentFactory(gym=gym_a, state=PaymentState.PENDING, paid_at=None, method=PaymentMethod.MPESA_PROMPT)
    PaymentFactory(gym=gym_a, state=PaymentState.PENDING, paid_at=None, method=PaymentMethod.MPESA_PROMPT)
    type(stuck).all_tenants.filter(pk=stuck.pk).update(created_at=timezone.now() - timedelta(minutes=5))
    VisitRequestFactory(gym=gym_a)
    old = VisitRequestFactory(gym=gym_a)
    type(old).all_tenants.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=2))
    VisitRequestFactory(gym=gym_a, state=VisitState.VISITED, visit_at=timezone.now() - timedelta(days=2))
    EquipmentFactory(gym=gym_a)
    Equipment.all_tenants.filter(pk=EquipmentFactory(gym=gym_a).pk).update(state=EquipmentState.UNDER_MAINTENANCE)
    StockItemFactory(gym=gym_a, on_hand=2, reorder_level=5)
    StockItemFactory(gym=gym_a, on_hand=2, reorder_level=5, is_active=False)
    StockItemFactory(gym=gym_a, on_hand=5, reorder_level=5)

    data = dashboard()

    assert data["expiring_soon"] == 1
    assert data["attention"] == {
        "visits_waiting": 2,
        "visits_waiting_over_a_day": 1,
        "prompts_stuck": 1,
        "expiring_soon": 1,
        "refunds_to_send": 0,
        "equipment_out_of_service": 1,
        "stock_to_reorder": 1,
    }
    assert data["visits_came_last_30_days"] == 1
    assert data["visits_joined_last_30_days"] == 0


def test_figures_stay_in_their_gym(dashboard, gym_b):
    PaymentFactory(gym=gym_b, paid_at=at_noon(gym_today(gym_b)))
    VisitRequestFactory(gym=gym_b)

    data = dashboard()

    assert data["signups_total"] == 0
    assert data["attention"]["visits_waiting"] == 0
