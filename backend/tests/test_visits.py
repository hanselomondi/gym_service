"""Visit requests: the public form, admins answering, the SMS, and expiry."""

from __future__ import annotations

import contextlib
from datetime import timedelta

import pytest
from django.core.management import call_command
from django.utils import timezone

from apps.core import tenant_context
from apps.core.api.throttling import VisitorRateThrottle
from apps.messaging.models import OutboundMessage
from apps.tenancy.models import Role
from apps.visits.models import VisitRequest, VisitState
from apps.visits.services import bookable_days, gym_today

from .factories import GymMembershipFactory, VisitRequestFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def gym(gym_a):
    gym_a.address = "Ngong Road, Nairobi"
    gym_a.phone = "+254700000001"
    gym_a.save()
    return gym_a


@pytest.fixture
def ask(client):
    def post(slug="ironworks", visitor="203.0.113.7", **overrides):
        body = {
            "name": "  Achieng   Otieno ",
            "phone_number": "0712 345 678",
            "preferred_day": overrides.pop("preferred_day", None) or str(gym_today_for(slug)),
            "part_of_day": "evening",
            **overrides,
        }
        url = f"/api/v1/public/gyms/{slug}/visit-requests/"
        return client.post(url, body, content_type="application/json", HTTP_X_VISITOR_IP=visitor)

    return post


def gym_today_for(slug):
    from apps.tenancy.models import Gym

    return gym_today(Gym.objects.get(slug=slug))


def sms_to(phone):
    return list(OutboundMessage.all_tenants.filter(recipient=phone).order_by("created_at"))


def requests_in(gym):
    with tenant_context.use_gym(gym):
        return list(VisitRequest.objects.order_by("created_at"))


def code(res):
    return res.json()["type"].rsplit("/", 1)[-1]


# --- The public form --------------------------------------------------------------------


def test_anyone_can_ask_to_visit(gym, ask):
    res = ask()

    assert res.status_code == 201, res.json()
    assert res.json()["name"] == "Achieng Otieno"
    assert res.json()["phone_number"] == "+254712345678"
    [visit] = requests_in(gym)
    assert (visit.state, visit.part_of_day, visit.preferred_day) == ("new", "evening", gym_today(gym))
    assert sms_to("+254712345678") == []  # nothing is sent until the gym answers


def test_public_gym_lists_the_days_you_can_ask_for(gym, client):
    days = client.get("/api/v1/public/gyms/ironworks/").json()["visit_days"]
    assert days == [str(d) for d in bookable_days(gym)]
    assert len(days) == 14


@pytest.mark.parametrize("offset", [-1, 14])
def test_days_outside_the_window_are_refused(gym, ask, offset):
    res = ask(preferred_day=str(gym_today(gym) + timedelta(days=offset)))
    assert res.status_code == 400
    assert code(res) == "visit-day-unavailable"


def test_a_bad_phone_number_names_the_field(gym, ask):
    res = ask(phone_number="12")
    assert res.status_code == 400
    assert "phone_number" in str(res.json())


def test_unknown_gym_is_404(db, ask):
    assert ask(slug="nowhere", preferred_day=str(timezone.now().date())).status_code == 404


def test_the_spam_trap_keeps_nothing(gym, ask):
    res = ask(website="http://spam.example")
    assert res.status_code == 201
    assert requests_in(gym) == []


def test_asking_again_before_an_answer_updates_the_request(gym, ask):
    ask()
    tomorrow = gym_today(gym) + timedelta(days=1)
    res = ask(name="Achieng O.", preferred_day=str(tomorrow), part_of_day="morning")

    assert res.status_code == 201
    [visit] = requests_in(gym)
    assert (visit.name, visit.preferred_day, visit.part_of_day) == ("Achieng O.", tomorrow, "morning")


def test_asking_again_after_booking_says_so(gym, ask):
    VisitRequestFactory(gym=gym, phone_number="+254712345678", state=VisitState.CONFIRMED, visit_at=timezone.now())
    res = ask()
    assert res.status_code == 409
    assert code(res) == "visit-already-booked"


def test_a_closed_request_does_not_stop_a_new_one(gym, ask):
    VisitRequestFactory(gym=gym, phone_number="+254712345678", state=VisitState.DECLINED)
    assert ask().status_code == 201


def test_each_gym_takes_a_limited_number_a_day(gym, ask, settings):
    settings.VISIT_REQUESTS_PER_GYM_PER_DAY = 2
    assert ask(phone_number="0711000001").status_code == 201
    assert ask(phone_number="0711000002").status_code == 201
    res = ask(phone_number="0711000003")
    assert res.status_code == 429
    assert code(res) == "too-many-visit-requests"


def test_the_rate_limit_counts_each_visitor_separately(gym, ask, monkeypatch):
    monkeypatch.setattr(VisitorRateThrottle, "THROTTLE_RATES", {"visit-requests": "2/hour"})
    assert ask(phone_number="0711000001", visitor="198.51.100.1").status_code == 201
    assert ask(phone_number="0711000002", visitor="198.51.100.1").status_code == 201
    assert ask(phone_number="0711000003", visitor="198.51.100.1").status_code == 429
    assert ask(phone_number="0711000004", visitor="198.51.100.2").status_code == 201


# --- Admins answering -------------------------------------------------------------------


@pytest.fixture
def admin(gym, admin_a, client_for):
    return client_for(admin_a, gym)


def transition(api, visit, name, **body):
    return api.post(f"/api/v1/visit-requests/{visit.pk}/transitions/{name}/", body, format="json")


def test_a_new_request_can_be_confirmed_or_declined(gym, admin):
    visit = VisitRequestFactory(gym=gym)
    res = admin.get(f"/api/v1/visit-requests/{visit.pk}/")
    assert sorted(res.json()["available_transitions"]) == ["confirm", "decline"]


def test_confirming_books_the_time_and_texts_it(gym, admin):
    visit = VisitRequestFactory(gym=gym, name="Brian Mwangi", phone_number="+254722000111")
    when = (timezone.now() + timedelta(days=2)).replace(hour=15, minute=30, second=0, microsecond=0)  # 18:30 Nairobi

    res = transition(admin, visit, "confirm", visit_at=when.isoformat())

    assert res.status_code == 200, res.json()
    assert res.json()["state"] == "confirmed"
    [sms] = sms_to("+254722000111")
    assert sms.body.startswith("Ironworks: Hi Brian, your visit is booked for ")
    assert "18:30 at Ngong Road, Nairobi. To change it, call +254700000001." in sms.body
    assert sms.kind == OutboundMessage.Kind.SERVICE


def test_confirming_again_moves_the_visit(gym, admin):
    visit = VisitRequestFactory(gym=gym, phone_number="+254722000111")
    transition(admin, visit, "confirm", visit_at=(timezone.now() + timedelta(days=1)).isoformat())
    res = transition(admin, visit, "confirm", visit_at=(timezone.now() + timedelta(days=3)).isoformat())

    assert res.status_code == 200
    assert "your visit has moved to" in sms_to("+254722000111")[-1].body


@pytest.mark.parametrize(
    ("body", "expected"),
    [({}, "visit-time-required"), ({"visit_at": "2020-01-01T10:00:00Z"}, "visit-time-in-past")],
)
def test_confirming_needs_a_future_time(gym, admin, body, expected):
    visit = VisitRequestFactory(gym=gym)
    res = transition(admin, visit, "confirm", **body)
    assert res.status_code == 400
    assert code(res) == expected
    visit.refresh_from_db()
    assert visit.state == "new"
    assert sms_to(visit.phone_number) == []


def test_declining_texts_the_visitor(gym, admin):
    visit = VisitRequestFactory(gym=gym, name="Brian Mwangi")
    res = transition(admin, visit, "decline", reason="Closed for a competition")

    assert res.status_code == 200
    assert res.json()["state"] == "declined"
    [sms] = sms_to(visit.phone_number)
    assert "sorry, we can't book your visit on" in sms.body
    assert "call +254700000001 or pick another day at http://ironworks.app.test/#visit" in sms.body


def test_declining_a_booked_visit_cancels_it(gym, admin):
    visit = VisitRequestFactory(gym=gym)
    transition(admin, visit, "confirm", visit_at=(timezone.now() + timedelta(days=1)).isoformat())
    transition(admin, visit, "decline")
    assert "we have to cancel your visit on" in sms_to(visit.phone_number)[-1].body


def test_no_show_waits_until_the_time_has_passed(gym, admin):
    upcoming = VisitRequestFactory(gym=gym, state=VisitState.CONFIRMED, visit_at=timezone.now() + timedelta(hours=2))
    passed = VisitRequestFactory(gym=gym, state=VisitState.CONFIRMED, visit_at=timezone.now() - timedelta(hours=2))

    upcoming_moves = admin.get(f"/api/v1/visit-requests/{upcoming.pk}/").json()["available_transitions"]
    assert sorted(upcoming_moves) == ["confirm", "decline", "visited"]
    assert transition(admin, upcoming, "no_show").status_code == 409
    res = transition(admin, passed, "no_show")
    assert res.status_code == 200
    assert res.json()["state"] == "no_show"


def test_recording_a_visit(gym, admin):
    visit = VisitRequestFactory(gym=gym, state=VisitState.CONFIRMED, visit_at=timezone.now() - timedelta(hours=1))
    res = transition(admin, visit, "visited")
    assert res.status_code == 200
    assert res.json()["available_transitions"] == []
    assert sms_to(visit.phone_number) == []


def test_nobody_can_expire_a_request_by_hand(gym, admin):
    visit = VisitRequestFactory(gym=gym)
    assert transition(admin, visit, "expire").status_code == 403


@pytest.mark.parametrize("role", [Role.STAFF, Role.INSTRUCTOR, Role.CLIENT])
def test_only_admins_see_visit_requests(gym, client_for, role):
    user = GymMembershipFactory(gym=gym, role=role).user
    assert client_for(user, gym).get("/api/v1/visit-requests/").status_code == 403


def test_admins_cannot_create_requests_themselves(gym, admin):
    res = admin.post("/api/v1/visit-requests/", {"name": "X"}, format="json")
    assert res.status_code in (404, 405)


def test_tabs_list_their_states_in_a_useful_order(gym, admin):
    now = timezone.now()
    older = VisitRequestFactory(gym=gym)
    newer = VisitRequestFactory(gym=gym)
    later = VisitRequestFactory(gym=gym, state=VisitState.CONFIRMED, visit_at=now + timedelta(days=3))
    sooner = VisitRequestFactory(gym=gym, state=VisitState.CONFIRMED, visit_at=now + timedelta(days=1))
    declined = VisitRequestFactory(gym=gym, state=VisitState.DECLINED)
    expired = VisitRequestFactory(gym=gym, state=VisitState.EXPIRED)

    def ids(tab):
        return [r["id"] for r in admin.get(f"/api/v1/visit-requests/?tab={tab}").json()["results"]]

    assert ids("new") == [str(older.pk), str(newer.pk)]
    assert ids("booked") == [str(sooner.pk), str(later.pk)]
    assert set(ids("closed")) == {str(declined.pk), str(expired.pk)}
    assert ids("visited") == []


def test_summary_counts(gym, admin):
    VisitRequestFactory(gym=gym)
    old = VisitRequestFactory(gym=gym)
    VisitRequest.all_tenants.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=2))
    VisitRequestFactory(gym=gym, state=VisitState.CONFIRMED, visit_at=timezone.now() + timedelta(days=1))
    VisitRequestFactory(gym=gym, state=VisitState.VISITED, visit_at=timezone.now() - timedelta(days=3))
    VisitRequestFactory(gym=gym, state=VisitState.NO_SHOW, visit_at=timezone.now() - timedelta(days=3))
    VisitRequestFactory(
        gym=gym,
        state=VisitState.JOINED,
        visit_at=timezone.now() - timedelta(days=5),
        membership=GymMembershipFactory(gym=gym),
    )

    res = admin.get("/api/v1/visit-requests/summary/")

    assert res.json() == {
        "new": 2,
        "confirmed": 1,
        "visited": 1,
        "closed": 2,
        "waiting_over_a_day": 1,
        "visited_last_30_days": 1,
        "came_last_30_days": 2,
        "joined_after_visit_last_30_days": 1,
    }


def test_join_is_not_an_admin_transition(gym, admin):
    visit = VisitRequestFactory(gym=gym, state=VisitState.VISITED, visit_at=timezone.now())

    res = admin.post(f"/api/v1/visit-requests/{visit.pk}/transitions/join/", {}, format="json")

    assert res.status_code == 403
    assert "join" not in admin.get(f"/api/v1/visit-requests/{visit.pk}/").json()["available_transitions"]


def test_joined_needs_a_membership(gym):
    from django.db import IntegrityError

    with pytest.raises(IntegrityError):
        VisitRequestFactory(gym=gym, state=VisitState.JOINED)


# --- Expiry -----------------------------------------------------------------------------


def test_unanswered_requests_expire_after_their_day(gym):
    past = VisitRequestFactory(gym=gym, preferred_day=gym_today(gym) - timedelta(days=1))
    today = VisitRequestFactory(gym=gym, preferred_day=gym_today(gym))
    booked = VisitRequestFactory(
        gym=gym,
        preferred_day=gym_today(gym) - timedelta(days=1),
        state=VisitState.CONFIRMED,
        visit_at=timezone.now() - timedelta(days=1),
    )

    call_command("expire_visit_requests")
    call_command("expire_visit_requests")  # safe to run twice

    states = {v.pk: v.state for v in requests_in(gym)}
    assert states == {past.pk: "expired", today.pk: "new", booked.pk: "confirmed"}
    assert sms_to(past.phone_number) == []


def test_the_same_number_asking_twice_at_once_gets_one_request(gym, monkeypatch):
    from apps.visits import services

    ask = {
        "name": "Achieng",
        "phone_number": "+254712345678",
        "preferred_day": gym_today(gym),
        "part_of_day": "evening",
    }
    with tenant_context.use_gym(gym):
        services.request_visit(gym, **ask)
        # The other request wasn't committed when this one looked for an open request.
        monkeypatch.setattr(VisitRequest.objects, "select_for_update", lambda: VisitRequest.objects.none())

        with pytest.raises(services.VisitAlreadyBooked, match="already has a visit request"):
            services.request_visit(gym, **ask)


def test_expiry_skips_a_request_answered_meanwhile(gym, monkeypatch):
    from apps.visits import services

    visit = VisitRequestFactory(gym=gym, preferred_day=gym_today(gym) - timedelta(days=1))
    real_atomic = services.transaction.atomic

    @contextlib.contextmanager
    def declined_meanwhile():
        VisitRequest.all_tenants.filter(pk=visit.pk).update(state=VisitState.DECLINED)
        with real_atomic():
            yield

    monkeypatch.setattr(services.transaction, "atomic", declined_meanwhile)

    assert services.expire_due(gym) == 0


def test_a_request_closed_meanwhile_cannot_be_joined(gym):
    """Onboarding found it joinable, but another admin declined it before the lock."""
    from apps.visits.services import VisitNotJoinable, record_join

    visit = VisitRequestFactory(gym=gym)
    stale = VisitRequest.all_tenants.get(pk=visit.pk)  # still `new` in memory
    VisitRequest.all_tenants.filter(pk=visit.pk).update(state=VisitState.DECLINED)
    member = GymMembershipFactory(gym=gym)

    with tenant_context.use_gym(gym), pytest.raises(VisitNotJoinable):
        record_join(member, visit=stale)

    assert VisitRequest.all_tenants.get(pk=visit.pk).state == VisitState.DECLINED
