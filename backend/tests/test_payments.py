"""Payments: quotes, cash and codes, M-Pesa prompts and callbacks, voiding, and who may do what."""

import base64
import json
from datetime import date, timedelta
from itertools import pairwise

import httpx
import pytest
from django.db import connection
from django.utils import timezone

from apps.core import tenant_context
from apps.messaging.models import OutboundMessage
from apps.payments import services
from apps.payments.gateways import DarajaGateway, FakeMpesaGateway
from apps.payments.models import MpesaAccount, Payment, PaymentMethod, PaymentState, ShortcodeType
from apps.subscriptions import services as subs
from apps.subscriptions.models import PlanCategory, PlanEligibility, SubscriptionPeriod, SubscriptionState
from apps.tenancy.models import Role

from .factories import (
    DependantFactory,
    EligibilityFactory,
    GymMembershipFactory,
    MpesaAccountFactory,
    PlanFactory,
    UserFactory,
)


@pytest.fixture
def gym(gym_a):
    with tenant_context.use_gym(gym_a):
        yield gym_a


@pytest.fixture
def standard(gym):
    return PlanFactory(gym=gym, name="Standard", price_kes=3500)


@pytest.fixture
def family(gym):
    return PlanFactory(gym=gym, name="Family of 4", price_kes=9000, category=PlanCategory.FAMILY, max_seats=4)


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
def member(gym):
    user = UserFactory(first_name="Wanjiru", last_name="Njoroge", phone_number="+254712345678")
    return GymMembershipFactory(gym=gym, user=user)


@pytest.fixture
def staff(gym):
    return GymMembershipFactory(gym=gym, role=Role.STAFF).user


@pytest.fixture
def sub(gym, member, standard, admin_a):
    return subs.subscribe(gym=gym, by=admin_a, member=member, plan=standard)


@pytest.fixture
def mpesa(gym):
    return MpesaAccountFactory(gym=gym)


@pytest.fixture
def instant_mpesa(monkeypatch):
    monkeypatch.setattr(FakeMpesaGateway, "ANSWER_AFTER", timedelta(0))


def cash(sub, by, *, periods=1, plan=None, amount=None):
    q = services.quote(sub, plan=plan, period_count=periods)
    return services.record_payment(
        sub,
        by=by,
        method=PaymentMethod.CASH,
        plan=plan,
        period_count=periods,
        amount_kes=q.amount_kes if amount is None else amount,
    )


def refresh(obj):
    return type(obj).all_tenants.get(pk=obj.pk)


# --- Quotes -------------------------------------------------------------------------------


def test_quote_is_price_times_periods_and_covers_whole_months(sub):
    today = subs.gym_today(sub.gym)
    q = services.quote(sub, period_count=3)
    assert q.plan.name == "Standard"
    assert (q.price_kes, q.amount_kes) == (3500, 10500)
    assert q.starts_on == today
    assert q.ends_on == subs.add_months(today, 3) - timedelta(days=1)


def test_quote_refuses_a_plan_too_small_for_the_people_on_it(sub, standard, family, admin_a):
    subs.change_plan(sub, by=admin_a, plan=family)
    DependantFactory(gym=sub.gym, subscription=sub)
    with pytest.raises(subs.SeatsFull):
        services.quote(sub, plan=standard)


def test_student_proof_limits_how_many_periods_can_be_bought(gym, member, student, admin_a):
    EligibilityFactory(gym=gym, user=member.user, valid_until=subs.gym_today(gym) + timedelta(days=40))
    sub = subs.subscribe(gym=gym, by=admin_a, member=member, plan=student)
    assert services.quote(sub, period_count=2).amount_kes == 5000
    with pytest.raises(services.StudentProofRunsOut, match="up to 2 periods"):
        services.quote(sub, period_count=3)


# --- Cash and codes -------------------------------------------------------------------------


def test_cash_payment_starts_the_membership_and_sends_a_receipt(sub, staff):
    payment = cash(sub, staff)

    assert payment.state == PaymentState.PAID
    assert payment.recorded_by == staff
    sub = refresh(sub)
    assert sub.state == SubscriptionState.ACTIVE
    period = SubscriptionPeriod.all_tenants.get(subscription=sub)
    assert period.payment_id == payment.pk
    assert sub.ends_on == period.ends_on
    receipt = OutboundMessage.all_tenants.get(recipient="+254712345678")
    assert "KES 3,500 in cash for Standard" in receipt.body
    assert payment.reference in receipt.body


def test_several_periods_follow_each_other(sub, staff):
    cash(sub, staff, periods=3)
    periods = list(SubscriptionPeriod.all_tenants.filter(subscription=sub).order_by("starts_on"))
    assert len(periods) == 3
    for before, after in pairwise(periods):
        assert after.starts_on == before.ends_on + timedelta(days=1)
    assert refresh(sub).ends_on == periods[-1].ends_on


def test_the_amount_must_be_what_the_quote_says(sub, staff):
    with pytest.raises(services.AmountChanged):
        cash(sub, staff, amount=3000)
    assert not Payment.all_tenants.exists()


def test_paying_for_another_plan_switches_to_it(sub, staff, family):
    cash(sub, staff, plan=family)
    sub = refresh(sub)
    assert sub.plan == family
    assert SubscriptionPeriod.all_tenants.get(subscription=sub).price_kes == 9000


def test_period_price_is_what_was_paid_even_if_the_plan_changes_later(sub, staff, standard):
    cash(sub, staff)
    standard.price_kes = 4000
    standard.save()
    assert SubscriptionPeriod.all_tenants.get(subscription=sub).price_kes == 3500


def test_an_mpesa_code_can_only_be_recorded_once(sub, staff):
    q = services.quote(sub)
    kwargs = dict(by=staff, method=PaymentMethod.MPESA_CODE, plan=None, period_count=1, amount_kes=q.amount_kes)
    services.record_payment(sub, mpesa_receipt="SLK4H7XY2Q", **kwargs)
    with pytest.raises(services.DuplicateMpesaCode):
        services.record_payment(sub, mpesa_receipt="SLK4H7XY2Q", **kwargs)


def test_a_cancelled_membership_cant_be_paid_for(sub, staff, admin_a):
    sub.cancel(by=admin_a)
    sub.save()
    with pytest.raises(subs.SubscriptionClosed):
        cash(sub, staff)


# --- M-Pesa prompts -------------------------------------------------------------------------


def prompt(sub, *, phone="+254712345678", by=None, periods=1):
    return services.request_prompt(sub, by=by, plan=None, period_count=periods, phone_number=phone)


def test_no_prompt_without_an_mpesa_account(sub):
    with pytest.raises(services.MpesaNotSetUp):
        prompt(sub)


def test_prompt_waits_then_is_paid_when_mpesa_says_so(sub, mpesa):
    payment = prompt(sub)
    assert payment.state == PaymentState.PENDING
    assert payment.checkout_request_id.startswith("ws_CO_FAKE")

    # The phone hasn't answered yet.
    assert services.check_payment(payment).state == PaymentState.PENDING

    FakeMpesaGateway.ANSWER_AFTER = timedelta(0)
    try:
        payment = services.check_payment(refresh(payment), now=timezone.now() + timedelta(seconds=30))
    finally:
        FakeMpesaGateway.ANSWER_AFTER = timedelta(seconds=4)
    assert payment.state == PaymentState.PAID
    assert payment.mpesa_receipt
    assert refresh(sub).state == SubscriptionState.ACTIVE


def test_declined_prompt_fails_with_a_reason(sub, mpesa, instant_mpesa):
    payment = prompt(sub, phone="+254712345000")
    payment = services.check_payment(payment, now=timezone.now() + timedelta(seconds=30))
    assert payment.state == PaymentState.FAILED
    assert "cancelled on the phone" in payment.failure_reason
    assert refresh(sub).state == SubscriptionState.PENDING_PAYMENT


def test_a_second_prompt_waits_for_the_first(sub, mpesa):
    prompt(sub)
    with pytest.raises(services.PaymentInProgress):
        prompt(sub)


def test_prompt_nobody_answers_is_given_up_after_ten_minutes(sub, mpesa):
    payment = prompt(sub)
    payment = services.check_payment(payment, now=timezone.now() + timedelta(minutes=11))
    assert payment.state == PaymentState.FAILED
    assert "No answer" in payment.failure_reason


def test_too_much_for_one_mpesa_payment(gym, member, admin_a, mpesa):
    pricey = PlanFactory(gym=gym, name="Annual corporate", price_kes=60_000)
    sub = subs.subscribe(gym=gym, by=admin_a, member=member, plan=pricey)
    with pytest.raises(services.TooMuchForMpesa):
        prompt(sub, periods=5)


# --- Safaricom's callback --------------------------------------------------------------------


def daraja_callback(payment, *, code=0, amount=None, receipt="SLK4H7XY2Q"):
    body = {
        "MerchantRequestID": "29115-34620561-1",
        "CheckoutRequestID": payment.checkout_request_id,
        "ResultCode": code,
        "ResultDesc": "The service request is processed successfully." if code == 0 else "Request cancelled by user",
    }
    if code == 0:
        body["CallbackMetadata"] = {
            "Item": [
                {"Name": "Amount", "Value": float(amount or payment.amount_kes)},
                {"Name": "MpesaReceiptNumber", "Value": receipt},
                {"Name": "Balance"},
                {"Name": "TransactionDate", "Value": 20261218102115},
                {"Name": "PhoneNumber", "Value": 254712345678},
            ]
        }
    return {"Body": {"stkCallback": body}}


def post_callback(client, token, payload):
    # Safaricom sends no X-Gym header and no credentials.
    return client.post(
        f"/api/v1/payments/mpesa/callback/{token}/", json.dumps(payload), content_type="application/json"
    )


def test_callback_settles_the_payment_once(client, sub, mpesa):
    payment = prompt(sub)
    for _ in range(2):  # Safaricom may send it twice
        res = post_callback(client, payment.callback_token, daraja_callback(payment))
        assert res.status_code == 200
        assert res.json() == {"ResultCode": 0, "ResultDesc": "Accepted"}

    payment = refresh(payment)
    assert payment.state == PaymentState.PAID
    assert payment.mpesa_receipt == "SLK4H7XY2Q"
    assert SubscriptionPeriod.all_tenants.filter(payment=payment).count() == 1


def test_callback_with_a_wrong_token_or_checkout_is_ignored(client, sub, mpesa):
    payment = prompt(sub)
    assert post_callback(client, "not-the-token", daraja_callback(payment)).status_code == 200
    other = daraja_callback(payment)
    other["Body"]["stkCallback"]["CheckoutRequestID"] = "ws_CO_someone_else"
    post_callback(client, payment.callback_token, other)
    post_callback(client, payment.callback_token, {"hello": "world"})
    assert refresh(payment).state == PaymentState.PENDING


def test_callback_for_a_different_amount_is_not_settled(client, sub, mpesa):
    payment = prompt(sub)
    post_callback(client, payment.callback_token, daraja_callback(payment, amount=1))
    assert refresh(payment).state == PaymentState.PENDING


def test_failure_callback_then_late_success_still_counts(client, sub, mpesa):
    payment = prompt(sub)
    post_callback(client, payment.callback_token, daraja_callback(payment, code=1032))
    assert refresh(payment).state == PaymentState.FAILED

    post_callback(client, payment.callback_token, daraja_callback(payment))
    payment = refresh(payment)
    assert payment.state == PaymentState.PAID
    assert refresh(sub).state == SubscriptionState.ACTIVE


# --- Voiding ---------------------------------------------------------------------------------


def test_voiding_removes_the_periods_and_moves_the_date_back(sub, staff, admin_a):
    first = cash(sub, staff)
    second = cash(sub, staff, periods=2)
    services.void_payment(second, by=admin_a, reason="Recorded twice")

    assert refresh(second).state == PaymentState.VOIDED
    sub = refresh(sub)
    assert sub.ends_on == SubscriptionPeriod.all_tenants.get(payment=first).ends_on
    assert sub.state == SubscriptionState.ACTIVE
    assert not SubscriptionPeriod.all_tenants.filter(payment=second).exists()


def test_voiding_the_only_payment_returns_to_unpaid(sub, staff, admin_a):
    payment = cash(sub, staff)
    services.void_payment(payment, by=admin_a, reason="Wrong person")
    sub = refresh(sub)
    assert sub.state == SubscriptionState.PENDING_PAYMENT
    assert sub.ends_on is None


def test_voiding_leaves_an_expired_membership_if_the_rest_has_ended(sub, staff, admin_a):
    cash(sub, staff)
    later = cash(sub, staff)
    today_after_first = SubscriptionPeriod.all_tenants.get(payment=later).starts_on + timedelta(days=3)
    services.void_payment(later, by=admin_a, reason="Mistake", today=today_after_first)
    assert refresh(sub).state == SubscriptionState.EXPIRED


def test_only_the_latest_payment_can_be_voided(sub, staff, admin_a):
    first = cash(sub, staff)
    cash(sub, staff)
    assert "void" not in [t.name for t in refresh(first).get_available_state_transitions()]


def test_voiding_needs_a_reason(sub, staff, admin_a):
    payment = cash(sub, staff)
    with pytest.raises(services.ReasonRequired):
        services.void_payment(payment, by=admin_a, reason="  ")


def test_a_voided_mpesa_code_frees_the_paid_until_date_but_keeps_the_record(sub, staff, admin_a):
    payment = cash(sub, staff)
    services.void_payment(payment, by=admin_a, reason="Wrong person")
    assert Payment.all_tenants.filter(pk=payment.pk).exists()
    history = SubscriptionPeriod.history.filter(payment_id=payment.pk, history_type="-")
    assert history.count() == 1
    assert "voided: Wrong person" in history.get().history_change_reason


# --- API: front desk --------------------------------------------------------------------------


@pytest.fixture
def desk(gym_a, staff, client_for):
    return client_for(staff, gym_a)


@pytest.fixture
def admin(gym_a, admin_a, client_for):
    return client_for(admin_a, gym_a)


def test_staff_find_a_member_and_take_cash(desk, sub):
    found = desk.get("/api/v1/subscriptions/", {"search": "0712 345"}).json()["results"]
    assert [s["id"] for s in found] == [str(sub.pk)]
    assert len(desk.get("/api/v1/subscriptions/", {"search": "Wanjiru Nj"}).json()["results"]) == 1
    assert desk.get("/api/v1/subscriptions/", {"search": "nobody"}).json()["results"] == []

    quote = desk.post("/api/v1/payments/quote/", {"subscription": str(sub.pk), "period_count": 2}).json()
    assert quote["quote"]["amount_kes"] == 7000
    assert quote["problem"] == ""
    assert {o["plan"]["name"] for o in quote["options"]} == {"Standard"}

    res = desk.post(
        "/api/v1/payments/",
        {"subscription": str(sub.pk), "method": "cash", "period_count": 2, "amount_kes": 7000},
    )
    assert res.status_code == 201, res.json()
    body = res.json()
    assert body["state"] == "paid"
    assert body["covers_to"] == str(refresh(sub).ends_on)
    assert body["available_transitions"] == []  # staff can't void


def test_quote_reports_blocked_choices_as_a_problem(desk, sub, student):
    res = desk.post("/api/v1/payments/quote/", {"subscription": str(sub.pk), "plan": str(student.pk)})
    body = res.json()
    assert res.status_code == 200
    assert body["quote"] is None
    assert "student" in body["problem"].lower()
    option = next(o for o in body["options"] if o["plan"]["name"] == "Student")
    assert option == {**option, "available": False, "reason": "Needs valid student proof"}


def test_wrong_amount_is_a_conflict(desk, sub):
    res = desk.post(
        "/api/v1/payments/", {"subscription": str(sub.pk), "method": "cash", "period_count": 1, "amount_kes": 1}
    )
    assert res.status_code == 409
    assert res.json()["type"].endswith("/amount-changed")


def test_mpesa_code_must_look_like_one(desk, sub):
    res = desk.post(
        "/api/v1/payments/",
        {
            "subscription": str(sub.pk),
            "method": "mpesa_code",
            "period_count": 1,
            "amount_kes": 3500,
            "mpesa_receipt": "abc",
        },
    )
    assert res.status_code == 400
    assert "mpesa_receipt" in res.json()["errors"]


def test_staff_cant_change_memberships(desk, member, standard):
    res = desk.post("/api/v1/subscriptions/", {"member": str(member.pk), "plan": str(standard.pk)})
    assert res.status_code == 403


def test_admin_voids_through_the_transition_endpoint(admin, desk, sub, staff):
    payment = cash(sub, staff)
    assert desk.post(f"/api/v1/payments/{payment.pk}/transitions/void/", {"reason": "x"}).status_code == 403
    res = admin.post(f"/api/v1/payments/{payment.pk}/transitions/void/", {"reason": "Wrong person"})
    assert res.status_code == 200, res.json()
    assert res.json()["state"] == "voided"
    assert refresh(sub).state == SubscriptionState.PENDING_PAYMENT


def test_void_without_a_reason_is_refused(admin, sub, staff):
    payment = cash(sub, staff)
    res = admin.post(f"/api/v1/payments/{payment.pk}/transitions/void/", {})
    assert res.status_code == 400
    assert res.json()["type"].endswith("/reason-required")
    assert refresh(payment).state == PaymentState.PAID


def test_nobody_confirms_a_payment_by_hand(admin, sub, mpesa):
    payment = prompt(sub)
    res = admin.post(f"/api/v1/payments/{payment.pk}/transitions/confirm/", {})
    assert res.status_code == 403


def test_desk_sends_a_prompt_and_checks_it(desk, sub, mpesa, instant_mpesa):
    res = desk.post(
        "/api/v1/payments/mpesa-prompt/",
        {"subscription": str(sub.pk), "phone_number": "0712 345 678"},
    )
    assert res.status_code == 202, res.json()
    body = res.json()
    assert (body["state"], body["phone_number"]) == ("pending", "+254712345678")

    checked = desk.post(f"/api/v1/payments/{body['id']}/check/").json()
    assert checked["state"] == "paid"


def test_day_summary_adds_up_paid_money(desk, sub, staff, admin_a):
    cash(sub, staff)
    voided = cash(sub, staff)
    services.void_payment(voided, by=admin_a, reason="Twice")
    summary = desk.get("/api/v1/payments/summary/").json()
    assert summary["total_kes"] == 3500
    assert summary["count"] == 1
    assert summary["by_method"]["cash"] == 3500


def test_members_and_instructors_cant_use_the_desk(gym_a, member, sub, client_for):
    as_member = client_for(member.user, gym_a)
    assert as_member.get("/api/v1/payments/").status_code == 403
    coach = GymMembershipFactory(gym=gym_a, role=Role.INSTRUCTOR).user
    assert client_for(coach, gym_a).get("/api/v1/subscriptions/").status_code == 403


# --- API: the member -------------------------------------------------------------------------


@pytest.fixture
def me(gym_a, member, client_for):
    return client_for(member.user, gym_a)


def test_member_prices_and_pays_their_own_renewal(me, sub, mpesa, instant_mpesa, gym):
    PlanFactory(gym=gym, name="Corporate", price_kes=2000, is_public=False)
    quote = me.post("/api/v1/my/payments/quote/", {"period_count": 3}).json()
    assert quote["quote"]["amount_kes"] == 10500
    assert quote["mpesa_enabled"] is True
    assert "Corporate" not in {o["plan"]["name"] for o in quote["options"]}

    res = me.post("/api/v1/my/payments/mpesa-prompt/", {"period_count": 3})
    assert res.status_code == 202, res.json()
    body = res.json()
    assert body["phone_number"] == "+254712345678"  # their own number by default
    assert "available_transitions" not in body

    paid = me.post(f"/api/v1/my/payments/{body['id']}/check/").json()
    assert paid["state"] == "paid"
    assert [p["reference"] for p in me.get("/api/v1/my/payments/").json()] == [body["reference"]]


def test_member_cant_pay_for_a_private_plan(me, sub, mpesa, gym):
    corporate = PlanFactory(gym=gym, name="Corporate", price_kes=2000, is_public=False)
    res = me.post("/api/v1/my/payments/mpesa-prompt/", {"plan": str(corporate.pk)})
    assert res.status_code == 400
    res = me.post("/api/v1/my/payments/quote/", {"plan": str(corporate.pk)})
    assert res.status_code == 400


def test_member_cant_check_someone_elses_payment(gym_a, me, gym, admin_a, mpesa, client_for, standard):
    other = GymMembershipFactory(gym=gym, user=UserFactory(phone_number="+254700000001"))
    other_sub = subs.subscribe(gym=gym, by=admin_a, member=other, plan=standard)
    payment = prompt(other_sub, phone="+254700000001")
    assert me.post(f"/api/v1/my/payments/{payment.pk}/check/").status_code == 404


def test_member_without_a_plan_gets_no_subscription(gym_a, gym, client_for):
    loner = GymMembershipFactory(gym=gym).user
    res = client_for(loner, gym_a).post("/api/v1/my/payments/quote/", {})
    assert res.status_code == 404
    assert res.json()["type"].endswith("/no-subscription")


# --- Daraja ----------------------------------------------------------------------------------


def daraja(handler):
    return DarajaGateway(transport=httpx.MockTransport(handler))


def test_daraja_sends_a_paybill_prompt(gym):
    account = MpesaAccountFactory(gym=gym, shortcode="174379", passkey="pk")
    seen = {}

    def handler(request):
        if request.url.path == "/oauth/v1/generate":
            assert request.headers["authorization"] == "Basic " + base64.b64encode(b"test-key:test-secret").decode()
            return httpx.Response(200, json={"access_token": "tok", "expires_in": "3599"})
        seen.update(json.loads(request.content))
        assert request.headers["authorization"] == "Bearer tok"
        return httpx.Response(
            200,
            json={
                "MerchantRequestID": "m-1",
                "CheckoutRequestID": "ws_CO_1",
                "ResponseCode": "0",
                "ResponseDescription": "Success. Request accepted for processing",
            },
        )

    sent = daraja(handler).send_prompt(
        account,
        phone="+254712345678",
        amount_kes=3500,
        reference="P7K2QH9M",
        description="Ironworks Gym",
        callback_url="https://api.test/cb/",
    )
    assert sent.checkout_request_id == "ws_CO_1"
    assert seen["TransactionType"] == "CustomerPayBillOnline"
    assert (seen["PartyA"], seen["PartyB"], seen["Amount"]) == ("254712345678", "174379", 3500)
    assert base64.b64decode(seen["Password"]).decode() == f"174379pk{seen['Timestamp']}"
    assert len(seen["TransactionDesc"]) <= 13


def test_daraja_till_pays_the_till_number(gym):
    account = MpesaAccountFactory(gym=gym, shortcode_type=ShortcodeType.TILL, shortcode="600111", till_number="512345")
    seen = {}

    def handler(request):
        if request.url.path == "/oauth/v1/generate":
            return httpx.Response(200, json={"access_token": "tok", "expires_in": "3599"})
        seen.update(json.loads(request.content))
        return httpx.Response(200, json={"CheckoutRequestID": "ws_CO_2", "ResponseCode": "0"})

    daraja(handler).send_prompt(
        account, phone="+254712345678", amount_kes=1, reference="P1", description="x", callback_url="https://a/"
    )
    assert (seen["TransactionType"], seen["BusinessShortCode"], seen["PartyB"]) == (
        "CustomerBuyGoodsOnline",
        "600111",
        "512345",
    )


def test_daraja_query_reads_processing_and_results(gym):
    account = MpesaAccountFactory(gym=gym)
    answers = iter(
        [
            httpx.Response(
                500, json={"errorCode": "500.001.1001", "errorMessage": "The transaction is being processed"}
            ),
            httpx.Response(
                200, json={"ResponseCode": "0", "ResultCode": "1032", "ResultDesc": "Request cancelled by user"}
            ),
        ]
    )

    def handler(request):
        if request.url.path == "/oauth/v1/generate":
            return httpx.Response(200, json={"access_token": "tok", "expires_in": "3599"})
        return next(answers)

    gateway = daraja(handler)
    assert gateway.query(account, "ws_CO_1") is None
    result = gateway.query(account, "ws_CO_1")
    assert (result.paid, result.result_code) == (False, "1032")
    assert "cancelled on the phone" in result.description


def test_daraja_callback_is_parsed(gym, standard, admin_a, member):
    sub = subs.subscribe(gym=gym, by=admin_a, member=member, plan=standard)
    payment = Payment(checkout_request_id="ws_CO_9", amount_kes=3500, subscription=sub)
    result = DarajaGateway().parse_callback(daraja_callback(payment))
    assert result.paid
    assert (result.receipt, result.amount_kes, result.phone) == ("SLK4H7XY2Q", 3500, "+254712345678")
    assert result.paid_at.date() == date(2026, 12, 18)


# --- Secrets at rest ---------------------------------------------------------------------------


def test_mpesa_keys_are_encrypted_in_the_database(mpesa):
    with connection.cursor() as cursor:
        cursor.execute("SELECT consumer_secret, passkey FROM payments_mpesaaccount WHERE id = %s", [mpesa.pk])
        stored_secret, stored_passkey = cursor.fetchone()
    assert stored_secret != "test-secret" and stored_passkey != "test-passkey"
    assert "test" not in stored_secret
    account = MpesaAccount.all_tenants.get(pk=mpesa.pk)
    assert (account.consumer_secret, account.passkey) == ("test-secret", "test-passkey")


# --- Edge cases --------------------------------------------------------------------------------


def test_plans_too_small_for_the_people_on_it_are_shown_but_blocked(sub, standard, family, admin_a):
    subs.change_plan(sub, by=admin_a, plan=family)
    DependantFactory(gym=sub.gym, subscription=sub)

    options = {o.plan.name: o for o in services.payable_plans(refresh(sub), include_private=True)}

    assert not options["Standard"].available
    assert options["Standard"].reason == "Covers 1; more people are on this membership"
    assert options["Family of 4"].available


@pytest.mark.parametrize("periods", [0, services.MAX_PERIODS_PER_PAYMENT + 1])
def test_a_payment_covers_one_to_the_most_periods(sub, periods):
    with pytest.raises(ValueError, match="period_count must be"):
        services.quote(sub, period_count=periods)


def test_prompts_are_not_recorded_by_hand(sub, staff):
    with pytest.raises(ValueError, match="Can't record a mpesa_prompt payment by hand"):
        services.record_payment(
            sub, by=staff, method=PaymentMethod.MPESA_PROMPT, plan=None, period_count=1, amount_kes=3500
        )


def test_a_code_recorded_at_the_same_moment_elsewhere_is_a_duplicate(sub, staff, monkeypatch):
    services.record_payment(
        sub,
        by=staff,
        method=PaymentMethod.MPESA_CODE,
        plan=None,
        period_count=1,
        amount_kes=3500,
        mpesa_receipt="SLK4H7XY2Q",
    )
    real_filter = Payment.objects.filter

    def misses_the_other_desk(*args, **kwargs):  # the other desk's row wasn't committed yet
        return Payment.objects.none() if "mpesa_receipt" in kwargs else real_filter(*args, **kwargs)

    monkeypatch.setattr(Payment.objects, "filter", misses_the_other_desk)

    with pytest.raises(services.DuplicateMpesaCode):
        services.record_payment(
            sub,
            by=staff,
            method=PaymentMethod.MPESA_CODE,
            plan=None,
            period_count=1,
            amount_kes=3500,
            mpesa_receipt="SLK4H7XY2Q",
        )


def test_receipts_go_by_email_to_people_without_a_phone(gym, standard, staff, admin_a):
    user = UserFactory(phone_number="", email="amina@example.com")
    sub = subs.subscribe(gym=gym, by=admin_a, member=GymMembershipFactory(gym=gym, user=user), plan=standard)

    payment = cash(sub, staff)

    message = OutboundMessage.all_tenants.get(recipient="amina@example.com")
    assert (message.channel, message.subject) == ("email", "Payment received")
    assert payment.reference in message.body


def test_mpesa_down_when_prompting_leaves_no_payment(sub, mpesa, monkeypatch):
    def down(self, *args, **kwargs):
        raise services.GatewayError("M-Pesa can't be reached right now.")

    monkeypatch.setattr(FakeMpesaGateway, "send_prompt", down)

    with pytest.raises(services.MpesaUnavailable, match="can't be reached"):
        prompt(sub)
    assert not Payment.objects.exists()


def test_a_receipt_arriving_after_the_status_check_is_filled_in(client, sub, mpesa, monkeypatch):
    from apps.payments.gateways import PromptResult

    payment = prompt(sub)
    # Daraja's status query says "paid" but doesn't give the M-Pesa code.
    monkeypatch.setattr(
        FakeMpesaGateway, "query", lambda self, account, checkout: PromptResult(checkout, True, "0", "Paid.")
    )
    payment = services.check_payment(payment, now=timezone.now() + timedelta(seconds=30))
    assert (payment.state, payment.mpesa_receipt) == (PaymentState.PAID, "")

    post_callback(client, payment.callback_token, daraja_callback(payment))

    assert refresh(payment).mpesa_receipt == "SLK4H7XY2Q"
    assert SubscriptionPeriod.all_tenants.filter(payment=payment).count() == 1


def test_late_answers_for_voided_or_paid_prompts_change_nothing(client, sub, mpesa, admin_a):
    payment = prompt(sub)
    post_callback(client, payment.callback_token, daraja_callback(payment))
    post_callback(client, payment.callback_token, daraja_callback(payment, code=1032))  # a failure after paying
    assert refresh(payment).state == PaymentState.PAID

    services.void_payment(refresh(payment), by=admin_a, reason="Paid twice")
    post_callback(client, payment.callback_token, daraja_callback(payment))
    assert refresh(payment).state == PaymentState.VOIDED


def test_money_for_a_cancelled_membership_is_kept_and_flagged(client, sub, mpesa, admin_a):
    payment = prompt(sub)
    sub = refresh(sub)
    sub.cancel(by=admin_a)
    sub.save()

    post_callback(client, payment.callback_token, daraja_callback(payment))

    payment = refresh(payment)
    assert payment.state == PaymentState.PAID
    assert "Refund it" in payment.failure_reason
    assert not SubscriptionPeriod.all_tenants.filter(payment=payment).exists()


def test_checking_a_payment_only_asks_when_it_should(sub, staff, mpesa):
    paid = cash(sub, staff)
    assert services.check_payment(paid) is paid  # not a pending prompt

    payment = prompt(sub)
    soon = timezone.now() + timedelta(seconds=30)
    payment = services.check_payment(payment, now=soon)
    checked_at = refresh(payment).last_checked_at
    services.check_payment(payment, now=soon + timedelta(seconds=1))  # checked a moment ago
    assert refresh(payment).last_checked_at == checked_at


def test_a_prompt_settled_while_waiting_for_the_lock_is_left_alone(client, sub, mpesa):
    payment = prompt(sub)
    post_callback(client, payment.callback_token, daraja_callback(payment))  # the callback won

    result = services.check_payment(payment, now=timezone.now() + timedelta(seconds=30))

    assert result.state == PaymentState.PAID


def test_without_the_mpesa_account_a_prompt_is_given_up_in_time(sub, mpesa):
    payment = prompt(sub)
    MpesaAccount.all_tenants.filter(pk=mpesa.pk).delete()

    assert services.check_payment(payment, now=timezone.now() + timedelta(minutes=2)).state == PaymentState.PENDING
    later = services.check_payment(refresh(payment), now=timezone.now() + timedelta(minutes=11))
    assert later.state == PaymentState.FAILED


def test_mpesa_down_when_checking_waits_for_later(sub, mpesa, monkeypatch):
    payment = prompt(sub)

    def down(self, account, checkout):
        raise services.GatewayError("down")

    monkeypatch.setattr(FakeMpesaGateway, "query", down)

    assert services.check_payment(payment, now=timezone.now() + timedelta(minutes=2)).state == PaymentState.PENDING


def test_voiding_a_plan_change_goes_back_to_the_old_plan(sub, staff, family, standard, admin_a):
    cash(sub, staff)
    switched = cash(sub, staff, plan=family)

    services.void_payment(switched, by=admin_a, reason="Wrong plan")

    assert refresh(sub).plan == standard


def test_other_payment_transitions_run_through_the_viewset(sub, mpesa):
    from apps.payments.api import PaymentViewSet

    payment = prompt(sub)

    PaymentViewSet().perform_transition(payment, "fail", by=None, reason="Given up", data={})

    assert refresh(payment).state == PaymentState.FAILED


def test_payments_filter_by_member_and_day(desk, sub, staff, member):
    payment = cash(sub, staff)
    today = refresh(payment).paid_at.date()

    by_member = desk.get("/api/v1/payments/", {"member": str(member.pk)}).json()["results"]
    by_day = desk.get("/api/v1/payments/", {"paid_on": str(today)}).json()["results"]
    other_day = desk.get("/api/v1/payments/", {"paid_on": str(today - timedelta(days=1))}).json()["results"]

    assert [p["id"] for p in by_member] == [str(payment.pk)] == [p["id"] for p in by_day]
    assert other_day == []


def test_day_summary_wants_an_iso_date(desk):
    res = desk.get("/api/v1/payments/summary/", {"day": "18/12/2026"})

    assert res.status_code == 400
    assert res.json()["errors"] == {"day": "Use YYYY-MM-DD."}


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"method": "mpesa_code"}, "mpesa_receipt"),
        ({"method": "cash", "phone_number": "12"}, "phone_number"),
    ],
    ids=["code-missing", "bad-phone"],
)
def test_recording_checks_the_fields(desk, sub, body, field):
    res = desk.post("/api/v1/payments/", {"subscription": str(sub.pk), "period_count": 1, "amount_kes": 3500, **body})

    assert res.status_code == 400
    assert field in res.json()["errors"]


def test_a_code_payment_keeps_the_payers_phone_and_cash_drops_the_code(desk, sub):
    code = desk.post(
        "/api/v1/payments/",
        {
            "subscription": str(sub.pk),
            "method": "mpesa_code",
            "period_count": 1,
            "amount_kes": 3500,
            "mpesa_receipt": "slk4h7xy2q",
            "phone_number": "0712 345 678",
        },
    ).json()
    assert (code["mpesa_receipt"], code["phone_number"]) == ("SLK4H7XY2Q", "+254712345678")

    cash_body = desk.post(
        "/api/v1/payments/",
        {"subscription": str(sub.pk), "method": "cash", "period_count": 1, "amount_kes": 3500, "mpesa_receipt": ""},
    ).json()
    assert cash_body["mpesa_receipt"] == ""


def test_desk_cant_use_another_gyms_plan(desk, sub, gym_b):
    with tenant_context.use_gym(gym_b):
        theirs = PlanFactory(gym=gym_b)

    res = desk.post("/api/v1/payments/quote/", {"subscription": str(sub.pk), "plan": str(theirs.pk)})

    assert res.status_code == 400
    assert res.json()["errors"] == {"plan": "Not found."}


def test_a_member_without_a_phone_must_give_one(gym_a, gym, standard, admin_a, mpesa, client_for):
    user = UserFactory(phone_number="", email="amina@example.com")
    member = GymMembershipFactory(gym=gym, user=user)
    subs.subscribe(gym=gym, by=admin_a, member=member, plan=standard)

    res = client_for(user, gym_a).post("/api/v1/my/payments/mpesa-prompt/", {})

    assert res.status_code == 400
    assert "phone_number" in res.json()["errors"]


def test_no_receipt_for_people_without_a_phone_or_email(gym, standard, staff, admin_a):
    user = UserFactory(phone_number="", email="")
    sub = subs.subscribe(gym=gym, by=admin_a, member=GymMembershipFactory(gym=gym, user=user), plan=standard)

    cash(sub, staff)

    assert not OutboundMessage.all_tenants.filter(kind="service", body__contains="we received").exists()
