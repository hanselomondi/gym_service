"""The schedule: class types, classes and shifts, weekly series, clashes and the timetable."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.core import tenant_context
from apps.scheduling import services
from apps.scheduling.models import WEEKS_AHEAD, ClassType, ItemKind, ItemState, ScheduleItem, Series
from apps.subscriptions.services import gym_today
from apps.tenancy.models import GymMembership, Role

from .factories import ClassTypeFactory, GymMembershipFactory, ScheduleItemFactory

pytestmark = pytest.mark.django_db
NAIROBI = ZoneInfo("Africa/Nairobi")


# --- Helpers ----------------------------------------------------------------------------


@pytest.fixture
def gym(gym_a):
    with tenant_context.use_gym(gym_a):
        yield gym_a


@pytest.fixture
def admin(gym, admin_a, client_for):
    return client_for(admin_a, gym)


@pytest.fixture
def coach(gym):
    return GymMembershipFactory(gym=gym, role=Role.INSTRUCTOR, user__first_name="Wanjiku")


@pytest.fixture
def hiit(gym):
    return ClassTypeFactory(gym=gym, name="HIIT", minutes=45, description="Short and hard.")


def local(days: int, hour: int, minute: int = 0) -> datetime:
    """`days` from today at hour:minute, Nairobi time."""
    return datetime.combine(timezone.localdate(timezone=NAIROBI) + timedelta(days=days), time(hour, minute), NAIROBI)


def code(res) -> str:
    return res.json()["type"].rsplit("/", 1)[-1]


def add_class(api, coach, class_type, starts_at, **extra):
    body = {"kind": "class", "class_type": class_type.pk, "person": coach.pk, "starts_at": starts_at.isoformat()}
    return api.post("/api/v1/schedule/", {**body, **extra}, format="json")


def add_shift(api, person, starts_at, minutes=240, **extra):
    body = {
        "kind": "shift",
        "title": "Floor shift",
        "person": person.pk,
        "starts_at": starts_at.isoformat(),
        "minutes": minutes,
    }
    return api.post("/api/v1/schedule/", {**body, **extra}, format="json")


def week(api, first: date, days: int = 7, **query):
    res = api.get("/api/v1/schedule/", {"start": first, "end": first + timedelta(days=days - 1), **query})
    assert res.status_code == 200, res.json()
    return res.json()


# --- Class types ------------------------------------------------------------------------


def test_admin_adds_and_renames_class_types(admin):
    res = admin.post("/api/v1/class-types/", {"name": "  Strength   Basics ", "minutes": 50}, format="json")
    assert res.status_code == 201, res.json()
    assert res.json()["name"] == "Strength Basics"
    assert res.json()["available_transitions"] == ["retire"]

    res = admin.patch(f"/api/v1/class-types/{res.json()['id']}/", {"name": "Strength"}, format="json")
    assert res.json()["name"] == "Strength"
    assert [t["name"] for t in admin.get("/api/v1/class-types/").json()] == ["Strength"]


def test_class_type_names_are_unique_per_gym_ignoring_case(admin, hiit, gym_b):
    ClassTypeFactory(gym=gym_b, name="Boxing")
    assert admin.post("/api/v1/class-types/", {"name": "hiit"}, format="json").status_code == 400
    assert admin.patch(f"/api/v1/class-types/{hiit.pk}/", {"name": "HIIT"}, format="json").status_code == 200
    assert admin.post("/api/v1/class-types/", {"name": "Boxing"}, format="json").status_code == 201


def test_retired_class_types_take_no_new_classes(admin, hiit, coach):
    res = admin.post(f"/api/v1/class-types/{hiit.pk}/transitions/retire/", {}, format="json")
    assert res.json()["state"] == "retired"

    res = add_class(admin, coach, hiit, local(1, 6))
    assert res.status_code == 400
    assert code(res) == "class-type-retired"

    admin.post(f"/api/v1/class-types/{hiit.pk}/transitions/reinstate/", {}, format="json")
    assert add_class(admin, coach, hiit, local(1, 6)).status_code == 201


def test_staff_can_read_class_types_but_not_change_them(gym, hiit, coach, client_for):
    api = client_for(coach.user, gym)
    assert api.get("/api/v1/class-types/").status_code == 200
    assert api.post("/api/v1/class-types/", {"name": "Yoga"}, format="json").status_code == 403


# --- Adding -----------------------------------------------------------------------------


def test_admin_adds_a_one_off_class(admin, coach, hiit):
    res = add_class(admin, coach, hiit, local(2, 18, 30))

    assert res.status_code == 201, res.json()
    item = res.json()
    assert item["name"] == "HIIT"
    assert item["minutes"] == 45  # the class type's length
    assert item["weekly"] is False
    assert item["person"]["first_name"] == "Wanjiku"
    assert item["available_transitions"] == ["cancel"]
    assert ScheduleItem.objects.get(pk=item["id"]).occurs_on == local(2, 0).date()


def test_a_weekly_class_fills_the_next_twelve_weeks(gym, admin, coach, hiit):
    res = add_class(admin, coach, hiit, local(1, 6), weekly=True, minutes=60)

    assert res.json()["weekly"] is True
    items = ScheduleItem.objects.order_by("starts_at")
    last = gym_today(gym) + timedelta(weeks=WEEKS_AHEAD)
    assert items.count() == len(range(1, (last - gym_today(gym)).days + 1, 7))
    assert {i.starts_at.astimezone(NAIROBI).time() for i in items} == {time(6)}
    assert {i.minutes for i in items} == {60}
    assert Series.objects.get().weekday == local(1, 6).weekday()


def test_a_shift_needs_a_name_and_a_length(admin, coach):
    body = {"kind": "shift", "person": coach.pk, "starts_at": local(1, 6).isoformat()}
    assert "title" in admin.post("/api/v1/schedule/", {**body, "minutes": 60}, format="json").json()["errors"]
    res = admin.post("/api/v1/schedule/", {**body, "title": "Front desk"}, format="json")
    assert "minutes" in res.json()["errors"]
    res = admin.post("/api/v1/schedule/", {**body, "title": "  Front   desk ", "minutes": 480}, format="json")
    assert res.status_code == 201
    assert (res.json()["name"], res.json()["class_type"]) == ("Front desk", None)


def test_a_class_needs_a_class_type(admin, coach):
    res = admin.post(
        "/api/v1/schedule/",
        {"kind": "class", "person": coach.pk, "starts_at": local(1, 6).isoformat()},
        format="json",
    )
    assert "class_type" in res.json()["errors"]
    with pytest.raises(services.ClassTypeRetired):
        services.add(coach.gym, services.Slot(ItemKind.CLASS, coach, 60), starts_at=local(1, 6), weekly=False)


@pytest.mark.parametrize(
    ("kind", "role", "allowed"),
    [
        ("class", Role.INSTRUCTOR, True),
        ("class", Role.ADMIN, True),
        ("class", Role.STAFF, False),
        ("class", Role.CLIENT, False),
        ("shift", Role.STAFF, True),
        ("shift", Role.INSTRUCTOR, True),
        ("shift", Role.CLIENT, False),
    ],
)
def test_who_can_be_booked(gym, admin, hiit, kind, role, allowed):
    person = GymMembershipFactory(gym=gym, role=role)
    res = add_class(admin, person, hiit, local(1, 6)) if kind == "class" else add_shift(admin, person, local(1, 6))
    assert res.status_code == (201 if allowed else 400)
    if not allowed:
        assert code(res) == "cannot-be-booked"


def test_people_who_left_cannot_be_booked(gym, admin, coach):
    coach.deactivate(by=None, reason="left")
    coach.save()
    assert code(add_shift(admin, coach, local(1, 6))) == "cannot-be-booked"


@pytest.mark.parametrize("when", [lambda: local(-1, 6), lambda: local(WEEKS_AHEAD * 7 + 1, 6)])
def test_only_from_now_to_twelve_weeks_ahead(admin, coach, hiit, when):
    res = add_class(admin, coach, hiit, when())
    assert res.status_code == 400
    assert code(res) == "outside-schedule-window"


def test_other_gyms_people_and_class_types_are_not_found(admin, coach, hiit, gym_b):
    theirs = GymMembershipFactory(gym=gym_b, role=Role.INSTRUCTOR)
    their_type = ClassTypeFactory(gym=gym_b)
    assert "person" in add_class(admin, theirs, hiit, local(1, 6)).json()["errors"]
    assert "class_type" in add_class(admin, coach, their_type, local(1, 6)).json()["errors"]


def test_only_admins_add(gym, coach, hiit, client_for):
    assert add_class(client_for(coach.user, gym), coach, hiit, local(1, 6)).status_code == 403


# --- Clashes ----------------------------------------------------------------------------


def test_two_classes_at_once_are_refused_and_named(admin, coach, hiit):
    add_class(admin, coach, hiit, local(1, 6))
    res = add_class(admin, coach, hiit, local(1, 6, 30))
    assert res.status_code == 409
    assert code(res) == "schedule-clash"
    assert "Wanjiku already has HIIT on" in res.json()["detail"]
    assert "06:00" in res.json()["detail"]


def test_back_to_back_is_fine(admin, coach, hiit):
    add_class(admin, coach, hiit, local(1, 6))
    assert add_class(admin, coach, hiit, local(1, 6, 45)).status_code == 201


def test_a_class_inside_your_own_shift_is_fine(admin, coach, hiit):
    assert add_shift(admin, coach, local(1, 5)).status_code == 201
    assert add_class(admin, coach, hiit, local(1, 6)).status_code == 201
    assert add_shift(admin, coach, local(1, 7)).status_code == 409


def test_a_weekly_class_clashing_in_a_later_week_is_refused_whole(admin, coach, hiit):
    add_class(admin, coach, hiit, local(15, 6))
    res = add_class(admin, coach, hiit, local(1, 6), weekly=True)
    assert res.status_code == 409
    assert ScheduleItem.objects.count() == 1
    assert not Series.objects.exists()


def test_a_cancelled_class_frees_the_time(admin, coach, hiit):
    first = add_class(admin, coach, hiit, local(1, 6)).json()
    admin.post(f"/api/v1/schedule/{first['id']}/transitions/cancel/", {}, format="json")
    assert add_class(admin, coach, hiit, local(1, 6)).status_code == 201

    res = admin.post(f"/api/v1/schedule/{first['id']}/transitions/reinstate/", {}, format="json")
    assert res.status_code == 409
    assert code(res) == "schedule-clash"


def test_the_database_refuses_double_booking_too(gym, coach, hiit):
    item = ScheduleItemFactory(gym=gym, person=coach, class_type=hiit)
    with pytest.raises(IntegrityError), transaction.atomic():
        ScheduleItemFactory(gym=gym, person=coach, class_type=hiit, starts_at=item.starts_at)


# --- Cancelling -------------------------------------------------------------------------


def test_cancel_and_reinstate_one_day(admin, coach, hiit):
    item = add_class(admin, coach, hiit, local(1, 6), weekly=True).json()

    res = admin.post(f"/api/v1/schedule/{item['id']}/transitions/cancel/", {"reason": "Coach away"}, format="json")
    assert (res.json()["state"], res.json()["available_transitions"]) == ("cancelled", ["reinstate"])
    assert ScheduleItem.objects.filter(state=ItemState.SCHEDULED).count() == ScheduleItem.objects.count() - 1

    res = admin.post(f"/api/v1/schedule/{item['id']}/transitions/reinstate/", {}, format="json")
    assert res.json()["state"] == "scheduled"


def test_past_items_cannot_be_cancelled_or_changed(gym, admin, coach, hiit):
    past = ScheduleItemFactory(gym=gym, person=coach, class_type=hiit, starts_at=timezone.now() - timedelta(hours=2))
    assert admin.get(f"/api/v1/schedule/{past.pk}/").json()["available_transitions"] == []
    assert admin.post(f"/api/v1/schedule/{past.pk}/transitions/cancel/", {}, format="json").status_code == 409

    res = admin.patch(f"/api/v1/schedule/{past.pk}/", {"scope": "this", "minutes": 30}, format="json")
    assert code(res) == "schedule-item-started"
    res = admin.post(f"/api/v1/schedule/{past.pk}/stop-repeating/")
    assert code(res) == "not-repeating"


# --- Changing ---------------------------------------------------------------------------


def test_change_just_this_one(admin, gym, coach, hiit):
    first = add_class(admin, coach, hiit, local(1, 6), weekly=True).json()
    other = GymMembershipFactory(gym=gym, role=Role.INSTRUCTOR, user__first_name="Otieno")
    boxing = ClassTypeFactory(gym=gym, name="Boxing")

    res = admin.patch(
        f"/api/v1/schedule/{first['id']}/",
        {
            "scope": "this",
            "person": str(other.pk),
            "class_type": str(boxing.pk),
            "starts_at": local(2, 7).isoformat(),
            "minutes": 30,
            "title": "ignored for classes",
        },
        format="json",
    )

    assert res.status_code == 200, res.json()
    changed = res.json()
    assert (changed["name"], changed["person"]["first_name"], changed["minutes"]) == ("Boxing", "Otieno", 30)
    assert changed["title"] == ""
    item = ScheduleItem.objects.get(pk=first["id"])
    assert item.occurs_on == local(1, 0).date()  # still the series' day
    assert ScheduleItem.objects.filter(person=coach).count() == ScheduleItem.objects.count() - 1


def test_moving_a_one_off_moves_its_day(admin, coach, hiit):
    item = add_class(admin, coach, hiit, local(1, 6)).json()
    body = {"scope": "this", "starts_at": local(3, 6).isoformat()}
    admin.patch(f"/api/v1/schedule/{item['id']}/", body, format="json")
    assert ScheduleItem.objects.get(pk=item["id"]).occurs_on == local(3, 0).date()


def test_changing_a_shift(admin, coach):
    item = add_shift(admin, coach, local(1, 6)).json()
    res = admin.patch(
        f"/api/v1/schedule/{item['id']}/",
        {"scope": "this", "title": "Morning desk", "class_type": None},
        format="json",
    )
    assert (res.json()["name"], res.json()["class_type"]) == ("Morning desk", None)
    res = admin.patch(f"/api/v1/schedule/{item['id']}/", {"scope": "this", "title": " "}, format="json")
    assert "title" in res.json()["errors"]


def test_a_class_keeps_a_class_type(admin, coach, hiit):
    item = add_class(admin, coach, hiit, local(1, 6)).json()
    res = admin.patch(f"/api/v1/schedule/{item['id']}/", {"scope": "this", "class_type": None}, format="json")
    assert "class_type" in res.json()["errors"]


def test_changing_this_one_into_a_clash_is_refused(admin, coach, hiit):
    add_class(admin, coach, hiit, local(1, 6))
    later = add_class(admin, coach, hiit, local(1, 8)).json()
    res = admin.patch(
        f"/api/v1/schedule/{later['id']}/", {"scope": "this", "starts_at": local(1, 6, 15).isoformat()}, format="json"
    )
    assert code(res) == "schedule-clash"
    # a cancelled one can be moved anywhere: it holds no time
    admin.post(f"/api/v1/schedule/{later['id']}/transitions/cancel/", {}, format="json")
    res = admin.patch(
        f"/api/v1/schedule/{later['id']}/", {"scope": "this", "starts_at": local(1, 6, 15).isoformat()}, format="json"
    )
    assert res.status_code == 200


def test_change_this_and_every_week_after(gym, admin, coach, hiit):
    add_class(admin, coach, hiit, local(1, 6), weekly=True)
    third = ScheduleItem.objects.order_by("starts_at")[2]

    res = admin.patch(
        f"/api/v1/schedule/{third.pk}/",
        {"scope": "following", "starts_at": (third.starts_at + timedelta(hours=12)).isoformat()},
        format="json",
    )

    assert res.status_code == 200, res.json()
    old, new = Series.objects.order_by("created_at")
    assert old.ends_on == third.occurs_on - timedelta(days=1)
    assert old.items.count() == 2
    assert new.start_time == time(18)
    times = [i.starts_at.astimezone(NAIROBI).hour for i in ScheduleItem.objects.order_by("starts_at")]
    assert times[:2] == [6, 6]
    assert set(times[2:]) == {18}


def test_changing_from_the_first_week_replaces_the_series(admin, coach, hiit):
    first = add_class(admin, coach, hiit, local(1, 6), weekly=True).json()
    admin.patch(f"/api/v1/schedule/{first['id']}/", {"scope": "following", "minutes": 30}, format="json")
    series = Series.objects.get()
    assert series.minutes == 30
    assert {i.minutes for i in ScheduleItem.objects.all()} == {30}


def test_a_one_off_has_no_following(admin, coach, hiit):
    item = add_class(admin, coach, hiit, local(1, 6)).json()
    res = admin.patch(f"/api/v1/schedule/{item['id']}/", {"scope": "following", "minutes": 30}, format="json")
    assert code(res) == "not-repeating"


# --- Stopping ---------------------------------------------------------------------------


def test_stop_repeating_keeps_earlier_weeks(admin, coach, hiit):
    add_class(admin, coach, hiit, local(1, 6), weekly=True)
    fourth = ScheduleItem.objects.order_by("starts_at")[3]

    assert admin.post(f"/api/v1/schedule/{fourth.pk}/stop-repeating/").status_code == 204

    assert ScheduleItem.objects.count() == 3
    assert Series.objects.get().ends_on == fourth.occurs_on - timedelta(days=1)


def test_stopping_from_the_first_week_removes_it(admin, coach, hiit):
    first = add_class(admin, coach, hiit, local(1, 6), weekly=True).json()
    admin.post(f"/api/v1/schedule/{first['id']}/stop-repeating/")
    assert not ScheduleItem.objects.exists()
    assert not Series.objects.exists()


def test_a_started_weekly_item_cannot_stop_repeating(gym, coach, hiit):
    series = services.add(gym, services.Slot(ItemKind.CLASS, coach, 60, hiit), starts_at=local(1, 6), weekly=True)
    ScheduleItem.objects.filter(pk=series.pk).update(starts_at=timezone.now() - timedelta(minutes=1))
    with pytest.raises(services.AlreadyStarted):
        services.stop_repeating(ScheduleItem.objects.get(pk=series.pk))


# --- Reading ----------------------------------------------------------------------------


def test_admin_sees_a_week_of_everything(gym, admin, coach, hiit):
    add_class(admin, coach, hiit, local(1, 6))
    add_shift(admin, coach, local(1, 5))
    add_class(admin, coach, hiit, local(9, 6))

    today = gym_today(gym)
    assert [i["kind"] for i in week(admin, today)] == ["shift", "class"]
    assert [i["kind"] for i in week(admin, today, kind="class")] == ["class"]
    assert len(week(admin, today, days=14)) == 3
    assert len(week(admin, today, person=str(admin_membership(gym).pk))) == 0


def admin_membership(gym) -> GymMembership:
    return GymMembership.objects.filter(role=Role.ADMIN).get()


def test_instructors_and_staff_see_only_their_own(gym, admin, coach, hiit, client_for):
    desk = GymMembershipFactory(gym=gym, role=Role.STAFF)
    add_class(admin, coach, hiit, local(1, 6))
    add_shift(admin, desk, local(1, 6))

    mine = week(client_for(coach.user, gym), gym_today(gym))
    assert [i["person"]["id"] for i in mine] == [str(coach.pk)]
    assert [i["kind"] for i in week(client_for(desk.user, gym), gym_today(gym))] == ["shift"]


def test_members_cannot_read_the_schedule(gym, client_for):
    member = GymMembershipFactory(gym=gym, role=Role.CLIENT)
    res = client_for(member.user, gym).get("/api/v1/schedule/", {"start": "2026-01-01", "end": "2026-01-01"})
    assert res.status_code == 403


@pytest.mark.parametrize(("start", "end"), [("2026-01-08", "2026-01-01"), ("2026-01-01", "2026-02-12")])
def test_the_range_is_bounded(admin, start, end):
    assert admin.get("/api/v1/schedule/", {"start": start, "end": end}).status_code == 400


# --- Keeping the window filled ----------------------------------------------------------


def test_extend_fills_the_window_and_skips_clashes(gym, coach, hiit, gym_b, caplog):
    services.add(gym, services.Slot(ItemKind.CLASS, coach, 60, hiit), starts_at=local(1, 6), weekly=True)
    stopped = services.add(
        gym, services.Slot(ItemKind.SHIFT, coach, 60, title="Desk"), starts_at=local(1, 12), weekly=True
    )
    services.stop_repeating(ScheduleItem.objects.filter(series=stopped.series).order_by("starts_at")[1])
    assert services.extend_all() == 0

    # As if a week went by: the last week isn't there yet, and a one-off sits in its slot.
    last = ScheduleItem.objects.filter(kind=ItemKind.CLASS).order_by("-starts_at")[0]
    last.delete()
    blocker = ScheduleItemFactory(gym=gym, person=coach, class_type=hiit, starts_at=last.starts_at)

    assert services.extend_all() == 0
    assert "Skipped HIIT every" in caplog.text

    blocker.delete()
    assert services.extend_all() == 1
    assert ScheduleItem.objects.filter(series=last.series, occurs_on=last.occurs_on).exists()


# --- Public timetable -------------------------------------------------------------------


def test_the_public_timetable_shows_classes_never_shifts(gym, admin, coach, hiit, client):
    ClassTypeFactory(gym=gym, name="Mobility")
    retired = ClassTypeFactory(gym=gym, name="Old")
    retired.retire(by=None)
    retired.save()
    add_class(admin, coach, hiit, local(1, 6))
    cancelled = add_class(admin, coach, hiit, local(2, 6)).json()
    admin.post(f"/api/v1/schedule/{cancelled['id']}/transitions/cancel/", {}, format="json")
    add_shift(admin, coach, local(1, 5))
    add_class(admin, coach, hiit, local(8, 6))

    res = client.get("/api/v1/public/gyms/ironworks/timetable/")

    assert res.status_code == 200
    body = res.json()
    assert body["start"] == gym_today(gym).isoformat()
    assert [t["name"] for t in body["class_types"]] == ["HIIT", "Mobility"]
    assert [(c["name"], c["instructor"], c["minutes"], c["state"]) for c in body["classes"]] == [
        ("HIIT", "Wanjiku", 45, "scheduled"),
        ("HIIT", "Wanjiku", 45, "cancelled"),
    ]
    later = client.get("/api/v1/public/gyms/ironworks/timetable/", {"start": local(7, 0).date().isoformat()})
    assert len(later.json()["classes"]) == 1


def test_the_public_timetable_needs_a_real_gym_and_date(gym, client):
    assert client.get("/api/v1/public/gyms/nowhere/timetable/").status_code == 404
    assert client.get("/api/v1/public/gyms/ironworks/timetable/", {"start": "soon"}).status_code == 400


def test_names_read_well(gym, coach, hiit):
    item = services.add(gym, services.Slot(ItemKind.CLASS, coach, 60, hiit), starts_at=local(1, 6), weekly=True)
    assert str(hiit) == "HIIT"
    assert str(item.series).startswith("HIIT every ")
    assert str(item).startswith("HIIT ")
    assert ClassType.objects.get() == hiit
