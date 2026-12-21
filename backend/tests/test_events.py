"""Events: registering, paying for a spot, cancelling, refunds, and the lists that show them."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from django.utils import timezone

from apps.core import tenant_context
from apps.core.fsm import available_transitions
from apps.events import services
from apps.events.models import Event, EventRegistration, EventState, RegistrationState
from apps.messaging.models import OutboundMessage
from apps.payments import services as payments
from apps.payments.gateways import FakeMpesaGateway
from apps.payments.models import Payment, PaymentMethod, PaymentPurpose, PaymentState
from apps.subscriptions import services as subs
from apps.tenancy.models import Role

from .factories import (
    EventFactory,
    EventRegistrationFactory,
    GymFactory,
    GymMembershipFactory,
    MpesaAccountFactory,
    PlanFactory,
    UserFactory,
)

pytestmark = pytest.mark.django_db
PHONE = "+254712345678"


# --- Helpers ----------------------------------------------------------------------------


@pytest.fixture
def gym(gym_a):
    with tenant_context.use_gym(gym_a):
        yield gym_a


@pytest.fixture
def plan(gym):
    return PlanFactory(gym=gym, name="Standard", price_kes=3500)


def paid_up(gym, plan, admin, *, phone=PHONE, first_name="Wanjiru"):
    """A client with an active, paid membership."""
    user = UserFactory(first_name=first_name, last_name="Njoroge", phone_number=phone)
    member = GymMembershipFactory(gym=gym, user=user)
    sub = subs.subscribe(gym=gym, by=admin, member=member, plan=plan)
    payments.record_payment(
        sub, by=admin, method=PaymentMethod.CASH, plan=None, period_count=1, amount_kes=plan.price_kes
    )
    return member


@pytest.fixture
def member(gym, plan, admin_a):
    return paid_up(gym, plan, admin_a)


@pytest.fixture
def other(gym, plan, admin_a):
    return paid_up(gym, plan, admin_a, phone="+254722000111", first_name="Otieno")


@pytest.fixture
def staff(gym):
    return GymMembershipFactory(gym=gym, role=Role.STAFF).user


@pytest.fixture
def hike(gym):
    return EventFactory(gym=gym, title="Ngong Hills hike", price_kes=500, capacity=30, description="Bring water.")


@pytest.fixture
def talk(gym):
    return EventFactory(gym=gym, title="Nutrition talk")


@pytest.fixture
def mpesa(gym):
    return MpesaAccountFactory(gym=gym)


@pytest.fixture
def instant_mpesa(monkeypatch):
    monkeypatch.setattr(FakeMpesaGateway, "ANSWER_AFTER", timedelta(0))


@pytest.fixture
def me(member, client_for, gym):
    return client_for(member.user, gym)


@pytest.fixture
def admin(gym, admin_a, client_for):
    return client_for(admin_a, gym)


@pytest.fixture
def desk(gym, staff, client_for):
    return client_for(staff, gym)


def refresh(obj):
    return type(obj).all_tenants.get(pk=obj.pk)


def code(res) -> str:
    return res.json()["type"].rsplit("/", 1)[-1]


def spot(event, member):
    return EventRegistration.all_tenants.filter(event=event, member=member).latest("created_at")


def cash_at_desk(event, member, by, **extra):
    return services.register_at_desk(
        event, member, by=by, method=PaymentMethod.CASH, amount_kes=event.price_kes, **extra
    )


def sms_to(phone):
    return list(OutboundMessage.all_tenants.filter(recipient=phone).values_list("body", flat=True))


# --- Free events ------------------------------------------------------------------------


def test_a_member_takes_and_gives_up_a_free_spot(me, talk, member):
    res = me.post(f"/api/v1/events/{talk.pk}/register/")
    assert res.status_code == 200
    body = res.json()
    assert body["going_count"] == 1
    assert body["spots_left"] is None
    assert body["my_registration"]["state"] == "going"
    assert body["my_registration"]["payment"] is None

    res = me.post(f"/api/v1/events/{talk.pk}/register/")
    assert res.status_code == 409 and code(res) == "already-registered"

    res = me.post(f"/api/v1/events/{talk.pk}/leave/")
    assert res.json()["my_registration"]["state"] == "cancelled"
    assert res.json()["going_count"] == 0
    assert me.post(f"/api/v1/events/{talk.pk}/leave/").status_code == 404

    # They can change their mind again.
    assert me.post(f"/api/v1/events/{talk.pk}/register/").json()["my_registration"]["state"] == "going"


def test_only_members_with_an_active_plan_can_register(gym, talk, client_for):
    lapsed = GymMembershipFactory(gym=gym)
    client = client_for(lapsed.user, gym)
    assert client.get(f"/api/v1/events/{talk.pk}/").json()["can_join"] is False
    res = client.post(f"/api/v1/events/{talk.pk}/register/")
    assert res.status_code == 409 and code(res) == "membership-required"


def test_members_with_an_active_plan_are_told_they_can_join(talk, me):
    assert me.get(f"/api/v1/events/{talk.pk}/").json()["can_join"] is True


def test_registration_closes_when_the_event_starts_unless_told_otherwise(gym, me, member):
    started = EventFactory(gym=gym, starts_at=timezone.now() - timedelta(days=2))
    res = me.post(f"/api/v1/events/{started.pk}/register/")
    assert res.status_code == 409 and code(res) == "registration-closed"

    challenge = EventFactory(
        gym=gym,
        title="December challenge",
        starts_at=timezone.now() - timedelta(days=5),
        ends_at=timezone.now() + timedelta(days=20),
        registration_closes_at=timezone.now() + timedelta(days=10),
    )
    assert me.post(f"/api/v1/events/{challenge.pk}/register/").status_code == 200


def test_platform_admins_without_a_membership_cant_register(gym, talk, client_for):
    operator = UserFactory()
    operator.is_platform_admin = True  # set per request from the token, never stored
    assert client_for(operator, gym).post(f"/api/v1/events/{talk.pk}/register/").status_code == 404


def test_drafts_are_hidden_from_members(gym, me, admin):
    draft = EventFactory(gym=gym, state=EventState.DRAFT)
    assert me.get(f"/api/v1/events/{draft.pk}/").status_code == 404
    assert me.post(f"/api/v1/events/{draft.pk}/register/").status_code == 404
    assert admin.get(f"/api/v1/events/{draft.pk}/").json()["available_transitions"] == ["cancel", "publish"]


def test_a_full_event_turns_people_away_until_someone_cancels(gym, member, other):
    small = EventFactory(gym=gym, capacity=1)
    services.register(small, member, by=member.user)
    assert services.spots_left(small) == 0
    with pytest.raises(services.EventFull):
        services.register(small, other, by=other.user)

    services.cancel_registration(spot(small, member), by=member.user, reason="", by_gym=False)
    assert services.register(small, other, by=other.user).state == RegistrationState.GOING


# --- Paid events: M-Pesa ------------------------------------------------------------------


def test_a_paid_spot_is_held_while_the_prompt_is_on_the_phone(hike, member, me, mpesa, instant_mpesa):
    res = me.post(f"/api/v1/events/{hike.pk}/register/")
    assert res.status_code == 200
    mine = res.json()["my_registration"]
    assert mine["state"] == "awaiting_payment"
    assert mine["payment"]["state"] == "pending"
    assert mine["payment"]["amount_kes"] == 500
    assert res.json()["going_count"] == 1  # the spot is held

    res = me.post(f"/api/v1/events/{hike.pk}/check-payment/")
    mine = res.json()["my_registration"]
    assert mine["state"] == "going"
    assert mine["payment"]["state"] == "paid"
    payment = Payment.all_tenants.get(pk=mine["payment"]["id"])
    assert payment.purpose == PaymentPurpose.EVENT
    assert payment.subscription is None
    assert any("for your spot at Ngong Hills hike" in body for body in sms_to(PHONE))


def test_paid_events_need_mpesa_and_a_phone(gym, hike, member, client_for, plan, admin_a):
    res = client_for(member.user, gym).post(f"/api/v1/events/{hike.pk}/register/")
    assert res.status_code == 409 and code(res) == "mpesa-not-set-up"

    MpesaAccountFactory(gym=gym)
    no_phone = paid_up(gym, plan, admin_a, phone="")
    api = client_for(no_phone.user, gym)
    assert "phone_number" in api.post(f"/api/v1/events/{hike.pk}/register/").json()["errors"]
    res = api.post(f"/api/v1/events/{hike.pk}/register/", {"phone_number": "12"}, format="json")
    assert "phone_number" in res.json()["errors"]
    res = api.post(f"/api/v1/events/{hike.pk}/register/", {"phone_number": "0722 000 222"}, format="json")
    assert res.json()["my_registration"]["payment"]["state"] == "pending"


def test_a_declined_prompt_frees_the_spot(hike, member, mpesa, instant_mpesa):
    registration = services.register(hike, member, by=member.user, phone_number="+254712345000")
    payment = registration.payments.get()
    payments.check_payment(payment, now=timezone.now() + timedelta(seconds=30))
    assert refresh(registration).state == RegistrationState.LAPSED
    assert services.spots_taken(hike) == 0


def test_a_second_prompt_waits_for_the_first_then_reuses_the_spot(hike, member, mpesa, staff):
    registration = services.register(hike, member, by=member.user, phone_number=PHONE)
    with pytest.raises(payments.PaymentInProgress):
        services.register(hike, member, by=member.user, phone_number=PHONE)

    Payment.all_tenants.filter(registration=registration).update(created_at=timezone.now() - timedelta(minutes=3))
    again = services.register(hike, member, by=member.user, phone_number=PHONE)
    assert again.pk == registration.pk
    assert again.payments.count() == 2

    # One prompt timing out doesn't free the spot while the other is still on its way.
    first = again.payments.order_by("created_at").first()
    payments.check_payment(first, now=timezone.now() + timedelta(minutes=11))
    assert refresh(registration).state == RegistrationState.AWAITING_PAYMENT
    # Only payments move a spot on; staff can only cancel it.
    assert [t.name for t in available_transitions(refresh(registration), staff)] == ["cancel"]

    # Paying cash at the desk instead takes the same spot.
    assert cash_at_desk(hike, member, staff).pk == registration.pk
    assert refresh(registration).state == RegistrationState.GOING


def daraja_success(payment):
    item = [
        {"Name": "Amount", "Value": float(payment.amount_kes)},
        {"Name": "MpesaReceiptNumber", "Value": "SLK4H7XY2Q"},
        {"Name": "PhoneNumber", "Value": 254712345678},
    ]
    callback = {
        "MerchantRequestID": "1",
        "CheckoutRequestID": payment.checkout_request_id,
        "ResultCode": 0,
        "ResultDesc": "ok",
        "CallbackMetadata": {"Item": item},
    }
    return {"Body": {"stkCallback": callback}}


def post_callback(client, payment):
    url = f"/api/v1/payments/mpesa/callback/{payment.callback_token}/"
    return client.post(url, json.dumps(daraja_success(payment)), content_type="application/json")


def time_out(registration):
    payment = registration.payments.get()
    payments.check_payment(payment, now=timezone.now() + timedelta(minutes=11))
    assert refresh(registration).state == RegistrationState.LAPSED
    return refresh(payment)


def test_money_arriving_late_takes_the_spot_if_one_is_free(client, hike, member, mpesa):
    registration = services.register(hike, member, by=member.user, phone_number=PHONE)
    payment = time_out(registration)

    for _ in range(2):  # Safaricom may send it twice
        post_callback(client, payment)
    assert refresh(registration).state == RegistrationState.GOING
    assert refresh(payment).state == PaymentState.PAID


def test_money_arriving_after_the_spot_went_is_owed_back(client, gym, member, other, mpesa):
    small = EventFactory(gym=gym, price_kes=800, capacity=1)
    registration = services.register(small, member, by=member.user, phone_number=PHONE)
    payment = time_out(registration)
    cash_at_desk(small, other, other.user)  # someone else took the last spot

    post_callback(client, payment)
    payment = refresh(payment)
    assert payment.state == PaymentState.REFUND_DUE
    assert "after the spot was gone" in payment.failure_reason
    assert refresh(registration).state == RegistrationState.LAPSED
    assert any("We'll send it back" in body for body in sms_to(PHONE))

    post_callback(client, payment)  # a repeat changes nothing
    assert refresh(payment).state == PaymentState.REFUND_DUE


def test_paying_twice_for_one_spot_owes_the_second_back(hike, member, mpesa, instant_mpesa):
    registration = services.register(hike, member, by=member.user, phone_number=PHONE)
    Payment.all_tenants.filter(registration=registration).update(created_at=timezone.now() - timedelta(minutes=3))
    services.register(hike, member, by=member.user, phone_number=PHONE)
    first, second = registration.payments.order_by("created_at")
    payments.check_payment(second)
    assert refresh(registration).state == RegistrationState.GOING
    payments.check_payment(first)
    assert refresh(first).state == PaymentState.REFUND_DUE


def test_too_much_for_one_mpesa_payment(gym, member, mpesa):
    pricey = EventFactory(gym=gym, price_kes=300_000)
    with pytest.raises(payments.TooMuchForMpesa):
        services.register(pricey, member, by=member.user, phone_number=PHONE)


def test_a_member_who_cancels_a_paid_spot_gets_no_refund(hike, member, staff, me):
    cash_at_desk(hike, member, staff)
    res = me.post(f"/api/v1/events/{hike.pk}/leave/")
    assert res.json()["my_registration"]["state"] == "cancelled"
    assert res.json()["my_registration"]["payment"]["state"] == "paid"


# --- The front desk ---------------------------------------------------------------------


def test_the_front_desk_takes_cash_for_a_spot(desk, hike, member):
    url = f"/api/v1/events/{hike.pk}/registrations/"
    res = desk.post(url, {"member": member.pk}, format="json")
    assert res.status_code == 400 and code(res) == "payment-required"

    res = desk.post(url, {"member": member.pk, "method": "cash", "amount_kes": 400}, format="json")
    assert res.status_code == 409 and code(res) == "amount-changed"

    res = desk.post(url, {"member": member.pk, "method": "mpesa_code", "amount_kes": 500}, format="json")
    assert "mpesa_receipt" in res.json()["errors"]

    body = {"member": member.pk, "method": "cash", "amount_kes": 500, "mpesa_receipt": "SLK4H7XY2Q", "phone_number": ""}
    res = desk.post(url, body, format="json")
    assert res.status_code == 201
    row = res.json()
    assert row["state"] == "going"
    assert row["member"]["first_name"] == "Wanjiru"
    assert row["payments"][0]["method"] == "cash"
    assert row["payments"][0]["mpesa_receipt"] == ""

    res = desk.post(url, body, format="json")
    assert res.status_code == 409 and code(res) == "already-registered"

    listed = desk.get(url).json()
    assert [r["id"] for r in listed] == [row["id"]]


def test_an_mpesa_code_counts_once_across_memberships_and_events(desk, gym, hike, member, other, talk):
    url = f"/api/v1/events/{hike.pk}/registrations/"
    body = {"member": member.pk, "method": "mpesa_code", "amount_kes": 500, "mpesa_receipt": "slk4h7xy2q"}
    assert desk.post(url, {**body, "phone_number": "0712 345 678"}, format="json").status_code == 201
    res = desk.post(url, {**body, "member": other.pk}, format="json")
    assert res.status_code == 409 and code(res) == "duplicate-mpesa-code"

    # Free events need no payment.
    free = {"member": other.pk, "mpesa_receipt": ""}
    res = desk.post(f"/api/v1/events/{talk.pk}/registrations/", free, format="json")
    assert res.status_code == 201 and res.json()["payments"] == []


def test_the_desk_cant_add_someone_from_another_gym(desk, talk):
    stranger = GymMembershipFactory(gym=GymFactory())
    res = desk.post(f"/api/v1/events/{talk.pk}/registrations/", {"member": stranger.pk}, format="json")
    assert "member" in res.json()["errors"]


def test_a_receipt_that_races_another_insert_is_a_duplicate(hike, member, staff, monkeypatch):
    from django.db import IntegrityError

    def clash(*args, **kwargs):
        raise IntegrityError("uniq_mpesa_receipt")

    monkeypatch.setattr(Payment, "save", clash)
    with pytest.raises(payments.DuplicateMpesaCode):
        services.register_at_desk(
            hike, member, by=staff, method=PaymentMethod.MPESA_CODE, amount_kes=500, mpesa_receipt="SLK4H7XY2Q"
        )


def test_prompts_are_not_recorded_by_hand(hike, member, staff):
    registration = EventRegistrationFactory(
        gym=hike.gym, event=hike, member=member, state=RegistrationState.AWAITING_PAYMENT
    )
    with pytest.raises(ValueError):
        payments.record_event_payment(registration, by=staff, method=PaymentMethod.MPESA_PROMPT, amount_kes=500)


def test_members_and_coaches_dont_see_the_list_of_who_is_going(gym, me, talk, client_for):
    assert me.get(f"/api/v1/events/{talk.pk}/registrations/").status_code == 403
    coach = GymMembershipFactory(gym=gym, role=Role.INSTRUCTOR).user
    assert client_for(coach, gym).get(f"/api/v1/events/{talk.pk}/registrations/").status_code == 403


# --- The gym cancels --------------------------------------------------------------------


def test_cancelling_someones_spot_owes_them_their_money(desk, hike, member, staff):
    cash_at_desk(hike, member, staff)
    registration = spot(hike, member)

    res = desk.post(f"/api/v1/event-registrations/{registration.pk}/transitions/cancel/", {}, format="json")
    assert res.status_code == 200
    assert res.json()["state"] == "cancelled"
    assert res.json()["refund_due_kes"] == 500
    assert any("We'll send back your KES 500" in body for body in sms_to(PHONE))

    due = desk.get("/api/v1/event-registrations/", {"refund": "due"}).json()
    assert [(r["id"], r["event_title"]) for r in due] == [(str(registration.pk), registration.event.title)]

    url = f"/api/v1/event-registrations/{registration.pk}/refunded/"
    assert "note" in desk.post(url, {}, format="json").json()["errors"]
    res = desk.post(url, {"note": "Sent by M-Pesa, SLK4H7XY99"}, format="json")
    assert res.json()["refund_due_kes"] == 0
    assert res.json()["payments"][0]["state"] == "refunded"
    assert res.json()["payments"][0]["refund_note"] == "Sent by M-Pesa, SLK4H7XY99"
    assert desk.post(url, {"note": "again"}, format="json").status_code == 404
    assert desk.get("/api/v1/event-registrations/", {"refund": "due"}).json() == []


def test_a_refund_needs_a_note(hike, member, staff):
    cash_at_desk(hike, member, staff)
    registration = services.cancel_registration(spot(hike, member), by=staff, reason="Bus full", by_gym=True)
    with pytest.raises(payments.ReasonRequired):
        services.mark_refunded(registration.payments.get(), by=staff, note=" ")


def test_cancelling_a_free_spot_just_tells_them(talk, member, staff):
    services.register(talk, member, by=member.user)
    services.cancel_registration(spot(talk, member), by=staff, reason="", by_gym=True)
    assert any("your spot at Nutrition talk was cancelled." in body for body in sms_to(PHONE))


def test_cancelling_the_event_cancels_every_spot_and_owes_the_paid_ones(admin, gym, hike, member, other, staff):
    cash_at_desk(hike, member, staff)
    services.register_at_desk(
        hike, other, by=staff, method=PaymentMethod.MPESA_CODE, amount_kes=500, mpesa_receipt="SLK4H7XY2A"
    )
    url = f"/api/v1/events/{hike.pk}/transitions/cancel/"

    res = admin.post(url, {}, format="json")
    assert res.status_code == 400 and code(res) == "reason-required"

    res = admin.post(url, {"reason": "Heavy rain forecast."}, format="json")
    assert res.status_code == 200
    body = res.json()
    assert body["state"] == "cancelled"
    assert body["going_count"] == 0
    assert body["share_text"].startswith("Ironworks: Ngong Hills hike")
    assert "is cancelled. Everyone who paid will get their money back." in body["share_text"]
    assert EventRegistration.all_tenants.filter(event=hike, state=RegistrationState.CANCELLED).count() == 2
    assert Payment.all_tenants.filter(registration__event=hike, state=PaymentState.REFUND_DUE).count() == 2
    messages = sms_to(PHONE)
    assert any("is cancelled. Heavy rain forecast. We'll send back your KES 500." in m for m in messages)

    dashboard = admin.get("/api/v1/dashboard/").json()
    assert dashboard["attention"]["refunds_to_send"] == 2


def test_cancelled_and_past_events_dont_change(admin, gym, talk, admin_a):
    services.cancel_event(talk, by=admin_a, reason="Speaker ill")
    res = admin.patch(f"/api/v1/events/{talk.pk}/", {"title": "New"}, format="json")
    assert res.status_code == 409 and code(res) == "event-ended"


# --- Running events: admins -------------------------------------------------------------


def test_an_admin_adds_publishes_and_shares_an_event(admin, gym, me):
    starts = timezone.now() + timedelta(days=10)
    body = {
        "title": "  Ngong   Hills hike ",
        "description": "Bus leaves the gym at 06:30.",
        "location": "Ngong Hills gate",
        "starts_at": starts.isoformat(),
        "ends_at": (starts + timedelta(hours=6)).isoformat(),
        "capacity": 30,
        "price_kes": 1500,
    }
    res = admin.post("/api/v1/events/", body, format="json")
    assert res.status_code == 201
    event = res.json()
    assert event["title"] == "Ngong Hills hike"
    assert event["state"] == "draft"
    assert event["spots_left"] == 30
    assert event["registration_open"] is False
    assert me.get("/api/v1/events/").json() == []

    res = admin.post(f"/api/v1/events/{event['id']}/transitions/publish/", {}, format="json")
    assert res.json()["registration_open"] is True
    text = res.json()["share_text"]
    assert text.startswith("Ironworks: Ngong Hills hike, ")
    assert "Bus leaves the gym at 06:30." in text
    assert "KES 1,500, 30 spots. Register in the app: http://ironworks.app.test/me/events" in text
    assert [e["id"] for e in me.get("/api/v1/events/").json()] == [event["id"]]

    assert me.post("/api/v1/events/", body, format="json").status_code == 403


def test_event_times_must_make_sense(admin):
    now = timezone.now()

    def add(**times):
        body = {"title": "Hike", "starts_at": now + timedelta(days=1), "ends_at": now + timedelta(days=1, hours=2)}
        body.update(times)
        return admin.post("/api/v1/events/", {k: str(v) for k, v in body.items()}, format="json").json()["errors"]

    assert "ends_at" in add(ends_at=now + timedelta(hours=1))
    assert "ends_at" in add(starts_at=now - timedelta(days=3), ends_at=now - timedelta(days=2))
    assert "registration_closes_at" in add(registration_closes_at=now + timedelta(days=3))
    assert "title" in add(title="   ")


def test_price_and_limit_are_locked_by_who_is_going(admin, gym, hike, member, other, staff):
    cash_at_desk(hike, member, staff)
    cash_at_desk(hike, other, staff)
    url = f"/api/v1/events/{hike.pk}/"
    res = admin.patch(url, {"price_kes": 700}, format="json")
    assert res.status_code == 409 and code(res) == "event-locked"
    res = admin.patch(url, {"capacity": 1}, format="json")
    assert res.status_code == 409 and code(res) == "event-locked"

    res = admin.patch(url, {"capacity": 2, "price_kes": 500, "location": "Gym car park"}, format="json")
    assert res.status_code == 200
    assert res.json()["spots_left"] == 0
    assert res.json()["location"] == "Gym car park"


def test_the_list_shows_upcoming_past_or_a_range(admin, gym, talk):
    past = EventFactory(
        gym=gym, starts_at=timezone.now() - timedelta(days=3), ends_at=timezone.now() - timedelta(days=2)
    )
    assert [e["id"] for e in admin.get("/api/v1/events/").json()] == [str(talk.pk)]
    assert [e["id"] for e in admin.get("/api/v1/events/", {"when": "past"}).json()] == [str(past.pk)]
    assert past.state == EventState.PUBLISHED
    assert admin.get(f"/api/v1/events/{past.pk}/").json()["available_transitions"] == []

    day = talk.starts_at.date()
    week = {"start": day.isoformat(), "end": (day + timedelta(days=6)).isoformat()}
    assert [e["id"] for e in admin.get("/api/v1/events/", week).json()] == [str(talk.pk)]
    assert "end" in admin.get("/api/v1/events/", {"start": day.isoformat()}).json()["errors"]
    too_long = {"start": day.isoformat(), "end": (day + timedelta(days=60)).isoformat()}
    assert "end" in admin.get("/api/v1/events/", too_long).json()["errors"]


def test_when_reads_naturally():
    gym = GymFactory()
    sunday = datetime(2026, 12, 27, 4, tzinfo=UTC)  # 07:00 in Nairobi
    one_day = Event(gym=gym, starts_at=sunday, ends_at=sunday + timedelta(hours=6))
    assert services.when(one_day) == "Sun 27 Dec, 07:00–13:00"
    first = datetime(2026, 12, 1, 4, tzinfo=UTC)
    month = Event(gym=gym, starts_at=first, ends_at=first + timedelta(days=30, hours=14))
    assert services.when(month) == "1 Dec – 31 Dec"
    free = Event(gym=gym, title="Run club", starts_at=sunday, ends_at=one_day.ends_at, state=EventState.PUBLISHED)
    assert services.share_text(free) == (
        f"{gym.name}: Run club, Sun 27 Dec, 07:00–13:00.\n\n"
        f"Free for members. Register in the app: http://{gym.slug}.app.test/me/events"
    )


# --- Spots list (front desk) ------------------------------------------------------------


def test_the_spots_list_filters_by_event_and_has_no_create(desk, talk, hike, member, staff):
    services.register(talk, member, by=member.user)
    cash_at_desk(hike, member, staff)
    rows = desk.get("/api/v1/event-registrations/", {"event": str(talk.pk)}).json()
    assert [r["event"] for r in rows] == [str(talk.pk)]
    assert len(desk.get("/api/v1/event-registrations/").json()) == 2
    assert desk.post("/api/v1/event-registrations/", {}, format="json").status_code == 404


# --- Public site, payments and the dashboard -------------------------------------------


def test_the_public_site_lists_published_upcoming_events_featured_first(client, gym, talk, hike):
    EventFactory(gym=gym, state=EventState.DRAFT)
    later = talk.starts_at + timedelta(days=3)
    featured = EventFactory(
        gym=gym, title="Challenge", is_featured=True, starts_at=later, ends_at=later + timedelta(days=20)
    )
    EventFactory(gym=gym, starts_at=timezone.now() - timedelta(days=3), ends_at=timezone.now() - timedelta(days=2))
    EventFactory(gym=GymFactory())

    res = client.get("/api/v1/public/gyms/ironworks/events/")
    assert res.status_code == 200
    rows = res.json()
    assert rows[0]["id"] == str(featured.pk)
    assert {r["id"] for r in rows} == {str(featured.pk), str(talk.pk), str(hike.pk)}
    assert next(r for r in rows if r["id"] == str(hike.pk))["spots_left"] == 30
    assert client.get("/api/v1/public/gyms/nowhere/events/").status_code == 404


def test_event_money_counts_as_revenue_but_not_as_sign_ups(admin, gym, hike, member, staff):
    before = admin.get("/api/v1/dashboard/").json()
    cash_at_desk(hike, member, staff)
    after = admin.get("/api/v1/dashboard/").json()

    assert after["signups_total"] == before["signups_total"]
    month_before = before["revenue_by_month"][-1]
    month_after = after["revenue_by_month"][-1]
    assert month_after["cash_kes"] == month_before["cash_kes"] + 500

    # The payments list is for memberships; event payments sit with their event.
    listed = admin.get("/api/v1/payments/").json()["results"]
    assert all(p["plan"] is not None for p in listed)
    summary = admin.get("/api/v1/payments/summary/").json()
    assert summary["by_method"]["cash"] == 3500 + 500


def test_event_payments_cant_be_voided(hike, member, staff):
    cash_at_desk(hike, member, staff)
    payment = spot(hike, member).payments.get()
    assert payment.purpose == PaymentPurpose.EVENT
    assert "void" not in [t.name for t in payment.get_available_state_transitions()]


def test_a_failed_payment_for_a_spot_already_settled_changes_nothing(hike, member, staff):
    cash_at_desk(hike, member, staff)
    registration = spot(hike, member)
    payment = registration.payments.get()
    services.payment_failed(payment)
    assert refresh(registration).state == RegistrationState.GOING
