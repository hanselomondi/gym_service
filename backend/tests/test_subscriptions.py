"""Plans and subscriptions: dates, renewal plan, seats, expiry, and the API around them."""

from datetime import date, timedelta

import pytest

from apps.core import tenant_context
from apps.core.models import StateTransition
from apps.subscriptions import services
from apps.subscriptions.models import (
    Eligibility,
    EligibilityRule,
    Plan,
    PlanCategory,
    PlanEligibility,
    Seat,
    Subscription,
    SubscriptionState,
)
from apps.tenancy.models import GymMembership, Role

from .factories import DependantFactory, EligibilityFactory, GymMembershipFactory, PlanFactory, UserFactory

D = date


# --- Pure date rules --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("start", "months", "expected"),
    [
        (D(2026, 1, 15), 1, D(2026, 2, 15)),
        (D(2026, 1, 31), 1, D(2026, 2, 28)),
        (D(2028, 1, 31), 1, D(2028, 2, 29)),
        (D(2026, 11, 30), 3, D(2027, 2, 28)),
        (D(2026, 12, 5), 12, D(2027, 12, 5)),
    ],
)
def test_add_months_clamps_to_month_end(start, months, expected):
    assert services.add_months(start, months) == expected


@pytest.mark.parametrize(
    ("start", "count", "unit", "last_day"),
    [
        (D(2026, 1, 15), 1, "month", D(2026, 2, 14)),
        (D(2026, 1, 31), 1, "month", D(2026, 2, 27)),
        (D(2026, 1, 1), 3, "month", D(2026, 3, 31)),
        (D(2026, 1, 1), 1, "day", D(2026, 1, 1)),
        (D(2026, 1, 1), 2, "week", D(2026, 1, 14)),
    ],
)
def test_period_end_is_inclusive(start, count, unit, last_day):
    assert services.period_end(start, count, unit) == last_day


def test_student_id_without_expiry_lasts_12_months():
    assert services.eligibility_valid_until("student_id", today=D(2026, 3, 1)) == D(2027, 3, 1)
    assert services.eligibility_valid_until("student_id", today=D(2026, 3, 1), card_expiry=D(2026, 9, 30)) == D(
        2026, 9, 30
    )


def test_age_rule_ends_the_day_before_the_birthday():
    assert services.eligibility_valid_until(
        "age_under", today=D(2026, 3, 1), date_of_birth=D(2003, 6, 10), age_limit=25
    ) == D(2028, 6, 9)


# --- Fixtures -----------------------------------------------------------------------------


@pytest.fixture
def gym(gym_a):
    with tenant_context.use_gym(gym_a):
        yield gym_a


@pytest.fixture
def standard(gym):
    return PlanFactory(gym=gym, name="Standard", price_kes=3500)


@pytest.fixture
def student(gym, standard):
    return PlanFactory(
        gym=gym,
        name="Student",
        price_kes=2500,
        category=PlanCategory.STUDENT,
        eligibility=PlanEligibility.STUDENT,
        graduates_to=standard,
    )


@pytest.fixture
def family(gym):
    return PlanFactory(gym=gym, name="Family of 4", price_kes=9000, category=PlanCategory.FAMILY, max_seats=4)


@pytest.fixture
def member(gym):
    return GymMembershipFactory(gym=gym, user=UserFactory(first_name="Wanjiru", last_name="Njoroge"))


def subscribe(gym, member, plan, **kw):
    return services.subscribe(gym=gym, by=None, member=member, plan=plan, **kw)


# --- Subscribing and periods ------------------------------------------------------------------


def test_first_payment_starts_the_subscription(gym, member, standard):
    sub = subscribe(gym, member, standard)
    assert sub.state == SubscriptionState.PENDING_PAYMENT
    assert sub.ends_on is None

    period = services.add_period(sub, today=D(2026, 1, 15))

    sub.refresh_from_db()
    assert sub.state == SubscriptionState.ACTIVE
    assert (period.starts_on, period.ends_on) == (D(2026, 1, 15), D(2026, 2, 14))
    assert sub.ends_on == D(2026, 2, 14)
    assert period.price_kes == 3500
    assert period.plan_snapshot["name"] == "Standard"
    assert [s.user_id for s in period.seats.all()] == [member.user_id]


def test_paying_early_never_loses_days(gym, member, standard):
    sub = subscribe(gym, member, standard)
    services.add_period(sub, today=D(2026, 1, 15))
    second = services.add_period(sub, today=D(2026, 2, 10))
    assert (second.starts_on, second.ends_on) == (D(2026, 2, 15), D(2026, 3, 14))


def test_renewing_after_expiry_starts_today(gym, member, standard):
    sub = subscribe(gym, member, standard)
    services.add_period(sub, today=D(2026, 1, 15))
    assert services.expire_due(gym, today=D(2026, 2, 15)) == 1
    sub.refresh_from_db()
    assert sub.state == SubscriptionState.EXPIRED

    period = services.add_period(sub, today=D(2026, 3, 3))
    sub.refresh_from_db()
    assert sub.state == SubscriptionState.ACTIVE
    assert period.starts_on == D(2026, 3, 3)


def test_expiry_waits_until_the_last_day_is_over(gym, member, standard):
    sub = subscribe(gym, member, standard)
    services.add_period(sub, today=D(2026, 1, 15))
    assert services.expire_due(gym, today=D(2026, 2, 14)) == 0
    assert services.expire_due(gym, today=D(2026, 2, 15)) == 1
    assert services.expire_due(gym, today=D(2026, 2, 15)) == 0  # idempotent
    sub.refresh_from_db()
    assert sub.state == SubscriptionState.EXPIRED


def test_a_price_change_only_affects_later_periods(gym, member, standard):
    sub = subscribe(gym, member, standard)
    first = services.add_period(sub, today=D(2026, 1, 15))
    standard.price_kes = 4000
    standard.save()
    second = services.add_period(sub, today=D(2026, 2, 1))
    first.refresh_from_db()
    assert (first.price_kes, second.price_kes) == (3500, 4000)


def test_one_open_subscription_per_person(gym, member, standard):
    subscribe(gym, member, standard)
    with pytest.raises(services.AlreadySubscribed):
        subscribe(gym, member, standard)


def test_cancelled_subscriptions_can_be_replaced(gym, member, standard):
    sub = subscribe(gym, member, standard)
    sub.cancel(reason="moved away")
    sub.save()
    assert subscribe(gym, member, standard).pk != sub.pk


def test_deactivated_people_cant_be_subscribed(gym, standard):
    gone = GymMembershipFactory(gym=gym, state=GymMembership.State.DEACTIVATED)
    with pytest.raises(services.NotAMember):
        subscribe(gym, gone, standard)


def test_invited_people_can_be_subscribed_before_they_activate(gym, standard):
    invited = GymMembershipFactory(gym=gym, state=GymMembership.State.INVITED)
    assert subscribe(gym, invited, standard).state == SubscriptionState.PENDING_PAYMENT


# --- Students ------------------------------------------------------------------------------


def test_student_plans_need_valid_proof(gym, member, student):
    with pytest.raises(services.NotEligible):
        subscribe(gym, member, student)
    EligibilityFactory(gym=gym, user=member.user)
    assert subscribe(gym, member, student).plan == student


def test_students_graduate_at_renewal_when_proof_runs_out(gym, member, student, standard):
    proof = EligibilityFactory(gym=gym, user=member.user)  # valid today, so they can join
    sub = subscribe(gym, member, student)
    Eligibility.objects.filter(pk=proof.pk).update(valid_until=D(2026, 2, 20))
    proof.refresh_from_db()
    services.add_period(sub, today=D(2026, 1, 15))

    # Proof ends mid-term: the period already paid keeps its student price.
    renewal_on = D(2026, 2, 15)
    assert services.resolve_renewal_plan(sub, renewal_on).reason == "same"
    assert services.resolve_renewal_plan(sub, D(2026, 3, 15)).reason == "graduated"

    services.add_period(sub, today=D(2026, 2, 15))  # renews 15 Feb, proof still valid
    third = services.add_period(sub, today=D(2026, 3, 10))  # starts 15 Mar, proof gone
    sub.refresh_from_db()
    assert third.plan == standard and third.price_kes == 3500
    assert sub.plan == standard
    assert StateTransition.objects.filter(object_id=str(sub.pk)).exists()
    assert proof.is_valid_on(D(2026, 2, 20)) and not proof.is_valid_on(D(2026, 2, 21))


def test_revoked_proof_does_not_count(gym, member, student):
    proof = EligibilityFactory(gym=gym, user=member.user)
    proof.revoke(reason="fake card")
    proof.save()
    with pytest.raises(services.NotEligible):
        subscribe(gym, member, student)


# --- Retiring plans --------------------------------------------------------------------------


def test_retiring_a_plan_in_use_needs_a_replacement(gym, member, standard):
    subscribe(gym, member, standard)
    with pytest.raises(services.ReplacementRequired):
        services.retire_plan(standard, by=None, replacement=None)


def test_people_move_to_the_replacement_at_renewal(gym, member, standard):
    sub = subscribe(gym, member, standard)
    services.add_period(sub, today=D(2026, 1, 15))
    better = PlanFactory(gym=gym, name="Standard 2027", price_kes=3800)
    services.retire_plan(standard, by=None, replacement=better, reason="new prices")

    assert services.resolve_renewal_plan(sub, D(2026, 2, 15)).reason == "replaced"
    period = services.add_period(sub, today=D(2026, 2, 10))
    assert (period.plan, period.price_kes) == (better, 3800)


def test_nobody_new_joins_a_retired_plan(gym, member, standard):
    services.retire_plan(standard, by=None, replacement=None)
    with pytest.raises(services.PlanRetired):
        subscribe(gym, member, standard)


# --- Family seats ----------------------------------------------------------------------------


def test_the_holder_counts_as_a_seat(gym, member, family):
    sub = subscribe(gym, member, family)
    for _ in range(3):
        services.add_dependant(sub, by=None, first_name="Kid", last_name="N")
    with pytest.raises(services.SeatsFull):
        services.add_dependant(sub, by=None, first_name="Fifth", last_name="Person")


def test_the_holder_can_give_their_seat_away(gym, member, family):
    sub = subscribe(gym, member, family, holder_uses_seat=False)
    for _ in range(4):
        services.add_dependant(sub, by=None, first_name="Kid", last_name="N")
    period = services.add_period(sub, today=D(2026, 1, 1))
    assert period.seats.filter(user__isnull=False).count() == 0
    assert period.seats.count() == 4


def test_seats_are_fixed_for_the_term(gym, member, family):
    sub = subscribe(gym, member, family)
    services.add_dependant(sub, by=None, first_name="Amani", last_name="N")
    first = services.add_period(sub, today=D(2026, 1, 1))
    late = services.add_dependant(sub, by=None, first_name="Late", last_name="Joiner")

    assert first.seats.count() == 2
    assert not services.has_access(gym=gym, on=D(2026, 1, 10), dependant=late)

    second = services.add_period(sub, today=D(2026, 1, 20))
    assert second.seats.count() == 3
    assert services.has_access(gym=gym, on=second.starts_on, dependant=late)


def test_access_follows_the_paid_dates(gym, member, standard):
    sub = subscribe(gym, member, standard)
    services.add_period(sub, today=D(2026, 1, 15))
    user = member.user
    assert services.has_access(gym=gym, on=D(2026, 2, 14), user=user)
    assert not services.has_access(gym=gym, on=D(2026, 2, 15), user=user)  # no grace period
    sub.refresh_from_db()
    sub.suspend(reason="unpaid locker fee")
    sub.save()
    assert not services.has_access(gym=gym, on=D(2026, 1, 20), user=user)


def test_a_smaller_plan_with_too_many_dependants_is_refused(gym, member, family, standard):
    sub = subscribe(gym, member, family)
    services.add_dependant(sub, by=None, first_name="Amani", last_name="N")
    with pytest.raises(services.SeatsFull):
        services.change_plan(sub, by=None, plan=standard)


def test_seat_must_be_a_user_or_a_dependant(gym, member, standard):
    from django.db import IntegrityError, transaction

    sub = subscribe(gym, member, standard)
    period = services.add_period(sub, today=D(2026, 1, 1))
    with pytest.raises(IntegrityError), transaction.atomic():
        Seat.objects.create(gym=gym, period=period)


# --- API: plans ------------------------------------------------------------------------------


@pytest.fixture
def admin(gym_a, admin_a, client_for):
    return client_for(admin_a, gym_a)


def test_admin_creates_a_plan(admin):
    res = admin.post(
        "/api/v1/plans/",
        {"name": "Standard", "duration_count": 1, "duration_unit": "month", "price_kes": 3500},
    )
    assert res.status_code == 201, res.json()
    assert res.json()["state"] == "active"
    assert res.json()["available_transitions"] == ["retire"]
    assert res.json()["subscriber_count"] == 0


def test_a_student_plan_needs_a_graduation_plan(admin, standard):
    body = {"name": "Student", "duration_count": 1, "price_kes": 2500, "eligibility": "student"}
    res = admin.post("/api/v1/plans/", body)
    assert res.status_code == 400
    assert res.json()["type"].endswith("/invalid-plan")
    res = admin.post("/api/v1/plans/", {**body, "graduates_to": str(standard.pk)})
    assert res.status_code == 201, res.json()


def test_changing_a_price(admin, standard):
    res = admin.patch(f"/api/v1/plans/{standard.pk}/", {"price_kes": 3800})
    assert res.status_code == 200
    assert res.json()["price_kes"] == 3800


def test_retire_through_the_api(admin, gym, member, standard):
    subscribe(gym, member, standard)
    newer = PlanFactory(gym=gym, name="Standard v2")

    res = admin.post(f"/api/v1/plans/{standard.pk}/retire/", {"reason": "new prices"})
    assert res.status_code == 400
    assert res.json()["type"].endswith("/replacement-required")
    # The generic transition endpoint can't skip the rule either.
    assert admin.post(f"/api/v1/plans/{standard.pk}/transitions/retire/", {}).status_code == 409

    res = admin.post(f"/api/v1/plans/{standard.pk}/retire/", {"replacement": str(newer.pk), "reason": "new prices"})
    assert res.status_code == 200, res.json()
    assert res.json()["state"] == "retired"
    assert res.json()["replaced_by"]["name"] == "Standard v2"
    assert res.json()["available_transitions"] == ["reinstate"]


@pytest.mark.parametrize("role", [Role.CLIENT, Role.INSTRUCTOR, Role.STAFF])
def test_only_admins_manage_plans(gym, standard, client_for, role):
    user = GymMembershipFactory(gym=gym, role=role).user
    api = client_for(user, gym)
    assert api.get("/api/v1/plans/").status_code == 403
    assert api.patch(f"/api/v1/plans/{standard.pk}/", {"price_kes": 1}).status_code == 403


def test_public_plans_show_active_public_ones_only(client, gym, standard, student):
    PlanFactory(gym=gym, name="Staff only", is_public=False)
    retired = PlanFactory(gym=gym, name="Old")
    services.retire_plan(retired, by=None, replacement=None)
    PlanFactory(name="Another gym's plan")

    res = client.get("/api/v1/public/gyms/ironworks/plans/")
    assert res.status_code == 200
    assert [p["name"] for p in res.json()] == ["Student", "Standard"]
    assert client.get("/api/v1/public/gyms/nope/plans/").status_code == 404


# --- API: subscriptions --------------------------------------------------------------------------


def test_subscribing_through_the_api(admin, member, standard):
    res = admin.post("/api/v1/subscriptions/", {"member": str(member.pk), "plan": str(standard.pk)})
    assert res.status_code == 201, res.json()
    body = res.json()
    assert body["state"] == "pending_payment"
    assert body["member"] == str(member.pk)
    assert body["renewal"] == {"plan": body["plan"], "reason": "same"}
    assert body["periods"] == []
    # Payments start subscriptions; people can't.
    assert body["available_transitions"] == ["cancel"]
    sub_id = body["id"]
    res = admin.post(f"/api/v1/subscriptions/{sub_id}/transitions/start/", {})
    assert res.status_code == 403

    res = admin.post("/api/v1/subscriptions/", {"member": str(member.pk), "plan": str(standard.pk)})
    assert res.status_code == 409
    assert res.json()["type"].endswith("/already-subscribed")


def test_finding_a_persons_subscription_from_people(admin, gym, member, standard):
    subscribe(gym, member, standard)
    other = GymMembershipFactory(gym=gym)
    subscribe(gym, other, standard)
    res = admin.get(f"/api/v1/subscriptions/?member={member.pk}")
    assert [s["member"] for s in res.json()["results"]] == [str(member.pk)]


def test_student_needs_proof_then_works(admin, member, student):
    body = {"member": str(member.pk), "plan": str(student.pk)}
    res = admin.post("/api/v1/subscriptions/", body)
    assert res.status_code == 409
    assert res.json()["type"].endswith("/not-eligible")

    res = admin.post(
        "/api/v1/eligibilities/",
        {"member": str(member.pk), "rule": "student_id", "id_type": "UoN student ID", "id_last4": "4821"},
    )
    assert res.status_code == 201, res.json()
    assert res.json()["valid_today"] is True
    assert res.json()["id_last4"] == "4821"
    assert admin.post("/api/v1/subscriptions/", body).status_code == 201


def test_age_proof_for_someone_too_old_is_refused(admin, member):
    res = admin.post(
        "/api/v1/eligibilities/",
        {
            "member": str(member.pk),
            "rule": "age_under",
            "id_type": "National ID",
            "id_last4": "9921",
            "date_of_birth": "1990-01-01",
        },
    )
    assert res.status_code == 400
    assert res.json()["type"].endswith("/over-age-limit")


def test_only_the_last_four_characters_are_accepted(admin, member):
    res = admin.post(
        "/api/v1/eligibilities/",
        {"member": str(member.pk), "rule": "student_id", "id_type": "Student ID", "id_last4": "12345678"},
    )
    assert res.status_code == 400
    assert "id_last4" in res.json()["errors"]


def test_change_plan_and_dependants_through_the_api(admin, gym, member, standard, family):
    sub = subscribe(gym, member, standard)
    res = admin.post(f"/api/v1/subscriptions/{sub.pk}/change-plan/", {"plan": str(family.pk), "reason": "kids"})
    assert res.status_code == 200
    assert res.json()["plan"]["name"] == "Family of 4"

    res = admin.post(
        "/api/v1/dependants/",
        {"subscription": str(sub.pk), "first_name": "Amani", "last_name": "Njoroge", "phone_number": "0711 222 333"},
    )
    assert res.status_code == 201, res.json()
    assert res.json()["phone_number"] == "+254711222333"
    detail = admin.get(f"/api/v1/subscriptions/{sub.pk}/").json()
    assert detail["seats_used"] == 2
    assert [d["first_name"] for d in detail["dependants"]] == ["Amani"]

    dependant_id = res.json()["id"]
    res = admin.post(f"/api/v1/dependants/{dependant_id}/transitions/remove/", {"reason": "moved out"})
    assert res.status_code == 200
    assert admin.get(f"/api/v1/subscriptions/{sub.pk}/").json()["seats_used"] == 1


def test_cancel_and_suspend_need_admins(gym, member, standard, client_for):
    sub = subscribe(gym, member, standard)
    services.add_period(sub, today=services.gym_today(gym))
    api = client_for(member.user, gym)
    assert api.post(f"/api/v1/subscriptions/{sub.pk}/transitions/cancel/", {}).status_code == 403


# --- API: the member's own view ------------------------------------------------------------------


def test_member_sees_their_own_subscription(gym, member, family, client_for):
    sub = subscribe(gym, member, family)
    DependantFactory(gym=gym, subscription=sub, first_name="Amani")
    today = services.gym_today(gym)
    services.add_period(sub, today=today)

    res = client_for(member.user, gym).get("/api/v1/my/subscription/")
    assert res.status_code == 200, res.json()
    body = res.json()
    assert body["state"] == "active"
    assert body["days_left"] == (services.period_end(today, 1, "month") - today).days + 1
    assert body["current_period"]["plan_name"] == "Family of 4"
    holder_seat, dependant_seat = body["current_period"]["seats"]
    assert holder_seat == "Wanjiru Njoroge"
    assert dependant_seat.startswith("Amani ")
    assert [d["first_name"] for d in body["dependants"]] == ["Amani"]
    assert "holder" not in body and "available_transitions" not in body


def test_member_without_a_subscription_gets_404(gym, member, client_for):
    res = client_for(member.user, gym).get("/api/v1/my/subscription/")
    assert res.status_code == 404
    assert res.json()["type"].endswith("/no-subscription")


def test_graduation_is_shown_ahead_of_renewal(gym, member, student, client_for):
    today = services.gym_today(gym)
    EligibilityFactory(gym=gym, user=member.user, valid_until=today + timedelta(days=10))
    sub = subscribe(gym, member, student)
    services.add_period(sub, today=today)

    body = client_for(member.user, gym).get("/api/v1/my/subscription/").json()
    assert body["renewal"]["reason"] == "graduated"
    assert body["renewal"]["plan"]["name"] == "Standard"


# --- Rules at the edges ----------------------------------------------------------------------


def test_the_age_rule_needs_a_date_of_birth():
    with pytest.raises(ValueError, match="needs a date of birth"):
        services.eligibility_valid_until(EligibilityRule.AGE_UNDER, today=date(2026, 1, 1))


def test_plan_graduation_rules(gym, standard, student):
    rules = {"plan": standard, "eligibility": "", "max_seats": 1}
    with pytest.raises(services.PlanRulesBroken, match="graduate to itself"):
        services.check_plan_rules(**rules, graduates_to=standard)
    with pytest.raises(services.PlanRulesBroken, match="open to anyone"):
        services.check_plan_rules(**rules, graduates_to=student)
    retired = PlanFactory(gym=gym)
    services.retire_plan(retired, by=None, replacement=None)
    with pytest.raises(services.PlanRetired):
        services.check_plan_rules(**rules, graduates_to=retired)
    with pytest.raises(services.PlanRulesBroken, match="cover one person"):
        services.check_plan_rules(plan=None, eligibility="student", graduates_to=standard, max_seats=2)


def test_a_replacement_must_be_another_active_plan(gym, standard):
    with pytest.raises(services.PlanRulesBroken, match="different, active plan"):
        services.retire_plan(standard, by=None, replacement=standard)


def test_a_loop_of_replacements_stops(gym, member, standard):
    sub = subscribe(gym, member, standard)
    newer = PlanFactory(gym=gym, name="Standard v2")
    services.retire_plan(standard, by=None, replacement=newer)
    services.retire_plan(newer, by=None, replacement=None)
    Plan.all_tenants.filter(pk=newer.pk).update(replaced_by=standard)  # bad data: a loop

    plan = services.resolve_renewal_plan(Subscription.all_tenants.get(pk=sub.pk), services.gym_today(gym)).plan

    assert plan.pk in {standard.pk, newer.pk}


def test_on_a_one_person_plan_the_holder_takes_the_seat(gym, member, standard):
    with pytest.raises(services.PlanRulesBroken, match="holder uses the seat"):
        subscribe(gym, member, standard, holder_uses_seat=False)


def test_two_admins_subscribing_at_once_get_one_subscription(gym, member, standard, monkeypatch):
    subscribe(gym, member, standard)
    real_filter = Subscription.objects.filter

    def misses_the_other_admin(*args, **kwargs):  # the other admin's row wasn't committed yet
        return Subscription.objects.none() if "holder" in kwargs else real_filter(*args, **kwargs)

    monkeypatch.setattr(Subscription.objects, "filter", misses_the_other_admin)

    with pytest.raises(services.AlreadySubscribed):
        subscribe(gym, member, standard)


def test_nobody_named_has_no_access(gym):
    assert services.has_access(gym=gym, on=services.gym_today(gym)) is False


def test_seats_name_who_they_are_for(gym, member, standard):
    from apps.payments import services as payments

    sub = subscribe(gym, member, standard)
    payments.record_payment(sub, by=None, method="cash", plan=None, period_count=1, amount_kes=3500)
    seat = Seat.all_tenants.get(period__subscription=sub)

    assert str(seat) == f"seat {member.user_id} in {seat.period_id}"


# --- API at the edges ------------------------------------------------------------------------


def test_retiring_a_plan_into_another_gyms_plan_is_refused(admin, standard, gym_b):
    with tenant_context.use_gym(gym_b):
        theirs = PlanFactory(gym=gym_b)

    res = admin.post(f"/api/v1/plans/{standard.pk}/retire/", {"replacement": str(theirs.pk)})

    assert res.status_code == 400
    assert res.json()["errors"] == {"replacement": "Not found."}


def test_a_retired_plan_can_be_reinstated(admin, standard):
    admin.post(f"/api/v1/plans/{standard.pk}/retire/", {"reason": "old"})

    res = admin.post(f"/api/v1/plans/{standard.pk}/transitions/reinstate/", {"reason": "back"})

    assert res.status_code == 200, res.json()
    assert res.json()["state"] == "active"
    assert res.json()["replaced_by"] is None


def test_a_suspended_membership_can_be_reinstated(admin, gym, member, standard):
    from apps.payments import services as payments

    sub = subscribe(gym, member, standard)
    payments.record_payment(sub, by=None, method="cash", plan=None, period_count=1, amount_kes=3500)
    assert admin.post(f"/api/v1/subscriptions/{sub.pk}/transitions/suspend/", {"reason": "x"}).status_code == 200

    res = admin.post(f"/api/v1/subscriptions/{sub.pk}/transitions/reinstate/", {"reason": "y"})

    assert res.status_code == 200, res.json()
    assert res.json()["state"] == "active"


@pytest.mark.parametrize(
    ("body", "error"),
    [
        ({"rule": "age_under", "id_type": "National ID", "id_last4": "9921"}, "date_of_birth"),
        (
            {"rule": "student_id", "id_type": "Student ID", "id_last4": "4821", "card_expiry": "2020-01-31"},
            "card_expiry",
        ),
    ],
    ids=["age-without-birthday", "expired-card"],
)
def test_proof_needs_usable_dates(admin, member, body, error):
    res = admin.post("/api/v1/eligibilities/", {"member": str(member.pk), **body})

    assert res.status_code == 400
    assert error in res.json()["errors"]


def test_another_gyms_people_and_plans_are_not_found(admin, member, standard, gym_b):
    with tenant_context.use_gym(gym_b):
        their_member = GymMembershipFactory(gym=gym_b)
        their_plan = PlanFactory(gym=gym_b)

    proof = admin.post(
        "/api/v1/eligibilities/",
        {"member": str(their_member.pk), "rule": "student_id", "id_type": "ID", "id_last4": "1"},
    )
    sub = admin.post("/api/v1/subscriptions/", {"member": str(member.pk), "plan": str(their_plan.pk)})

    assert proof.json()["errors"] == {"member": "Not found."}
    assert sub.json()["errors"] == {"plan": "Not found."}


def test_proof_is_listed_per_person(admin, gym, member):
    EligibilityFactory(gym=gym, user=member.user)
    EligibilityFactory(gym=gym)

    res = admin.get(f"/api/v1/eligibilities/?member={member.pk}")

    assert len(res.json()["results"]) == 1


def test_dependant_phone_numbers_are_optional_but_checked(admin, gym, member, family):
    sub = subscribe(gym, member, family)
    body = {"subscription": str(sub.pk), "first_name": "Amani", "last_name": "Njoroge"}

    assert admin.post("/api/v1/dependants/", {**body, "phone_number": " "}).json()["phone_number"] == ""
    bad = admin.post("/api/v1/dependants/", {**body, "first_name": "Imani", "phone_number": "12"})
    assert bad.status_code == 400
    assert "phone_number" in bad.json()["errors"]
