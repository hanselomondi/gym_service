"""Notifications: the inbox, push, campaigns and the SMS allowance, alerts, and change notices."""

from __future__ import annotations

import json
from datetime import datetime, time, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from django.db.models import Sum
from django.utils import timezone
from pywebpush import WebPushException

from apps.core import tenant_context
from apps.events import services as events
from apps.events.models import EventState
from apps.messaging import services as messaging
from apps.messaging.models import Channel, OutboundMessage, PushSubscription
from apps.messaging.sms import segments
from apps.notifications import alerts, services
from apps.notifications.audiences import Target, resolve
from apps.notifications.models import Audience, Campaign, CampaignState, Notification, NotificationKind
from apps.payments import services as payments
from apps.payments.models import PaymentMethod
from apps.scheduling import services as schedule
from apps.scheduling.models import ItemKind
from apps.subscriptions import services as subs
from apps.subscriptions.models import PlanCategory, PlanEligibility, Subscription, SubscriptionState
from apps.subscriptions.services import gym_today
from apps.tenancy.models import GymMembership, Role

from .factories import (
    CampaignFactory,
    ClassTypeFactory,
    EligibilityFactory,
    EventFactory,
    EventRegistrationFactory,
    GymFactory,
    GymMembershipFactory,
    PlanFactory,
    UserFactory,
)

pytestmark = pytest.mark.django_db
NAIROBI = ZoneInfo("Africa/Nairobi")
PHONE = "+254712345678"


# --- Helpers ---------------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _push_on(settings):
    settings.VAPID_PUBLIC_KEY = "public-key"
    settings.VAPID_PRIVATE_KEY = "private-key"


@pytest.fixture
def pushed(monkeypatch):
    """Every push sent, as (endpoint, payload)."""
    sent: list[tuple[str, dict]] = []

    def webpush(*, subscription_info, data, **kwargs):
        sent.append((subscription_info["endpoint"], json.loads(data)))

    monkeypatch.setattr("apps.messaging.push.webpush", webpush)
    return sent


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
    OutboundMessage.all_tenants.all().delete()  # the receipt
    return member


@pytest.fixture
def member(gym, plan, admin_a):
    return paid_up(gym, plan, admin_a)


@pytest.fixture
def other(gym, plan, admin_a):
    return paid_up(gym, plan, admin_a, phone="+254722000111", first_name="Otieno")


@pytest.fixture
def coach(gym):
    return GymMembershipFactory(gym=gym, role=Role.INSTRUCTOR, user__first_name="Brian")


@pytest.fixture
def admin(gym, admin_a, client_for):
    return client_for(admin_a, gym)


def inbox(membership):
    return list(Notification.all_tenants.filter(user=membership.user).values_list("title", flat=True))


def sms(*, kind=None):
    rows = OutboundMessage.all_tenants.filter(channel=Channel.SMS)
    if kind:
        rows = rows.filter(kind=kind)
    return list(rows.values_list("recipient", "body"))


def device(membership, n=1):
    return PushSubscription.all_tenants.create(
        gym=membership.gym, user=membership.user, endpoint=f"https://push.example/{n}", p256dh="key", auth="auth"
    )


def at(gym, hour, days=0):
    """`days` from today at `hour`, gym time."""
    return datetime.combine(gym_today(gym) + timedelta(days=days), time(hour), ZoneInfo(gym.timezone))


def code(res) -> str:
    return res.json()["type"].rsplit("/", 1)[-1]


def set_end(membership, ends_on, state=None):
    rows = Subscription.all_tenants.filter(holder=membership.user)
    rows.update(ends_on=ends_on, **({"state": state} if state else {}))
    return rows.get()


# --- SMS parts -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "parts"),
    [("", 0), ("a" * 160, 1), ("a" * 161, 2), ("a" * 306, 2), ("a" * 307, 3), ("€" * 80, 1), ("€" * 81, 2)],
)
def test_plain_text_sms_parts(text, parts):
    assert segments(text) == parts


def test_one_emoji_makes_it_unicode():
    assert segments("a" * 70) == 1
    assert segments("a" * 69 + "🙂") == 2  # an emoji takes two places
    assert segments("\u2019" * 135) == 3


# --- Delivering push -------------------------------------------------------------------------


def test_push_goes_to_every_device_and_says_how_many(gym, member, pushed, django_capture_on_commit_callbacks):
    device(member, 1), device(member, 2)
    with django_capture_on_commit_callbacks(execute=True):
        services.notify(gym=gym, users=[member.user], kind=NotificationKind.CAMPAIGN, title="Hi", body="Hello")
    assert sorted(e for e, _ in pushed) == ["https://push.example/1", "https://push.example/2"]
    assert pushed[0][1] == {"title": "Hi", "body": "Hello", "url": "/inbox"}
    message = OutboundMessage.all_tenants.get(channel=Channel.PUSH)
    assert (message.state, message.provider_message_id) == ("sent", "2 devices")


def test_a_device_that_turned_notifications_off_is_forgotten(
    gym, member, monkeypatch, django_capture_on_commit_callbacks
):
    device(member)

    def gone(**kwargs):
        raise WebPushException("Gone", response=SimpleNamespace(status_code=410))

    monkeypatch.setattr("apps.messaging.push.webpush", gone)
    with django_capture_on_commit_callbacks(execute=True):
        services.notify(gym=gym, users=[member.user], kind=NotificationKind.CAMPAIGN, title="Hi", body="Hello")
    message = OutboundMessage.all_tenants.get(channel=Channel.PUSH)
    assert message.state == "failed" and "No device" in message.error
    assert not PushSubscription.all_tenants.exists()


def test_a_push_service_error_fails_the_message_and_keeps_the_device(
    gym, member, monkeypatch, django_capture_on_commit_callbacks
):
    device(member)

    def broken(**kwargs):
        raise WebPushException("Server error", response=SimpleNamespace(status_code=500))

    monkeypatch.setattr("apps.messaging.push.webpush", broken)
    with django_capture_on_commit_callbacks(execute=True):
        services.notify(gym=gym, users=[member.user], kind=NotificationKind.CAMPAIGN, title="Hi", body="Hello")
    message = OutboundMessage.all_tenants.get(channel=Channel.PUSH)
    assert message.state == "failed" and "500" in message.error
    assert PushSubscription.all_tenants.exists()


def test_no_push_is_queued_without_keys_or_devices(gym, member, other, settings):
    device(member)
    services.notify(gym=gym, users=[other.user], kind=NotificationKind.CAMPAIGN, title="Hi", body="Hello")
    assert not OutboundMessage.all_tenants.exists()  # Otieno has no device

    settings.VAPID_PRIVATE_KEY = ""
    services.notify(gym=gym, users=[member.user], kind=NotificationKind.CAMPAIGN, title="Hi", body="Hello")
    assert not OutboundMessage.all_tenants.exists()


def test_many_messages_go_on_a_background_thread(gym, member, other, settings, monkeypatch, pushed):
    settings.DELIVER_IN_BACKGROUND = True
    started, closed = [], []

    class Thread:
        def __init__(self, target, args, daemon):
            started.append(daemon)
            self.run = lambda: target(*args)

        def start(self):
            self.run()

    monkeypatch.setattr("apps.messaging.services.threading.Thread", Thread)
    monkeypatch.setattr("apps.messaging.services.close_old_connections", lambda: closed.append(True))
    device(member)
    messaging._deliver_in_background([m.pk for m in _queued(gym, member)])
    assert started == [True] and closed == [True] and len(pushed) == 1


def _queued(gym, member):
    message = messaging.push_message(gym=gym, user=member.user, title="Hi", body="Hello", url="/me", kind="service")
    message.save()
    return [message]


def test_messages_left_queued_are_delivered_by_the_job(gym, member, pushed):
    device(member)
    (message,) = _queued(gym, member)
    assert messaging.deliver_queued() == 0  # too fresh: its own delivery may still be running
    OutboundMessage.all_tenants.filter(pk=message.pk).update(created_at=timezone.now() - timedelta(minutes=5))
    assert messaging.deliver_queued() == 1
    assert OutboundMessage.all_tenants.get(pk=message.pk).state == "sent"
    assert len(pushed) == 1


# --- notify ----------------------------------------------------------------------------------


def test_a_dedupe_key_reaches_each_person_once(gym, member, other):
    for _ in range(2):
        services.notify(
            gym=gym,
            users=[member.user, other.user],
            kind=NotificationKind.EXPIRED,
            title="Ended",
            body="x",
            dedupe_key="expired:1",
        )
    assert Notification.all_tenants.count() == 2


def test_a_dedupe_race_is_lost_quietly(gym, member, monkeypatch):
    """Another run saved the same notification after this one looked."""
    Notification.all_tenants.create(
        gym=gym, user=member.user, kind=NotificationKind.EXPIRED, title="Ended", body="x", dedupe_key="k"
    )
    real_filter = Notification.objects.filter
    monkeypatch.setattr(Notification.objects, "filter", lambda **kw: real_filter(**kw).none())
    made = services.notify(
        gym=gym, users=[member.user], kind=NotificationKind.EXPIRED, title="Ended", body="x", dedupe_key="k"
    )
    assert made == [] and Notification.all_tenants.count() == 1


def test_sms_goes_only_to_people_with_a_number(gym, member):
    no_phone = GymMembershipFactory(gym=gym, user__phone_number="")
    services.notify(
        gym=gym,
        users=[member.user, no_phone.user],
        kind=NotificationKind.EXPIRY_TOMORROW,
        title="t",
        body="b",
        sms_body="Ironworks: hi",
        sms_to=[member.user, no_phone.user],
    )
    assert sms() == [(PHONE, "Ironworks: hi")]


# --- The inbox -------------------------------------------------------------------------------


def test_the_inbox_lists_my_notifications_newest_first(gym, member, other, client_for):
    for title in ["First", "Second"]:
        services.notify(gym=gym, users=[member.user], kind=NotificationKind.CAMPAIGN, title=title, body="b")
    services.notify(gym=gym, users=[other.user], kind=NotificationKind.CAMPAIGN, title="Not mine", body="b")
    me = client_for(member.user, gym)

    page = me.get("/api/v1/my/notifications/").json()
    assert [n["title"] for n in page["results"]] == ["Second", "First"]
    assert page["results"][0]["read"] is False and page["results"][0]["kind"] == "campaign"
    assert me.get("/api/v1/my/notifications/unread/").json() == {"unread": 2}

    first = page["results"][1]["id"]
    assert me.post(f"/api/v1/my/notifications/{first}/read/").json()["read"] is True
    assert [n["title"] for n in me.get("/api/v1/my/notifications/?unread=true").json()["results"]] == ["Second"]
    assert me.post("/api/v1/my/notifications/read-all/").json() == {"marked": 1}
    assert me.get("/api/v1/my/notifications/unread/").json() == {"unread": 0}


def test_someone_elses_notification_cant_be_marked(gym, member, other, client_for):
    (theirs,) = services.notify(gym=gym, users=[other.user], kind=NotificationKind.CAMPAIGN, title="t", body="b")
    res = client_for(member.user, gym).post(f"/api/v1/my/notifications/{theirs.pk}/read/")
    assert res.status_code == 404


def test_members_can_turn_off_gym_news_by_sms(gym, member, client_for):
    me = client_for(member.user, gym)
    assert me.get("/api/v1/my/notification-settings/").json() == {"campaign_sms": True, "push_available": True}
    res = me.patch("/api/v1/my/notification-settings/", {"campaign_sms": False}, format="json")
    assert res.json()["campaign_sms"] is False
    assert GymMembership.all_tenants.get(pk=member.pk).campaign_sms is False


def test_turning_push_on_and_off_for_a_device(gym, member, other, client_for, settings):
    body = {"endpoint": "https://push.example/a", "keys": {"p256dh": "key", "auth": "auth"}}
    assert client_for(member.user, gym).post("/api/v1/my/push-subscriptions/", body, format="json").status_code == 201
    # The same phone, now signed in as someone else, follows them.
    assert client_for(other.user, gym).post("/api/v1/my/push-subscriptions/", body, format="json").status_code == 201
    assert list(PushSubscription.all_tenants.values_list("user", flat=True)) == [other.user.pk]

    gone = client_for(other.user, gym).post(
        "/api/v1/my/push-subscriptions/forget/", {"endpoint": body["endpoint"]}, format="json"
    )
    assert gone.status_code == 204 and not PushSubscription.all_tenants.exists()

    settings.VAPID_PUBLIC_KEY = ""
    res = client_for(member.user, gym).post("/api/v1/my/push-subscriptions/", body, format="json")
    assert res.status_code == 400 and code(res) == "push-off"


def test_the_public_push_key(client, settings):
    assert client.get("/api/v1/public/push-key/").json() == {"public_key": "public-key"}
    settings.VAPID_PRIVATE_KEY = ""
    assert client.get("/api/v1/public/push-key/").json() == {"public_key": ""}


# --- Audiences -------------------------------------------------------------------------------


def test_each_audience(gym, plan, admin_a, member, other, coach):
    student_plan = PlanFactory(gym=gym, name="Student", category=PlanCategory.STUDENT)
    student = paid_up(gym, student_plan, admin_a, phone="+254733000222", first_name="Amani")
    lapsed = paid_up(gym, plan, admin_a, phone="+254744000333", first_name="Juma")
    set_end(lapsed, gym_today(gym) - timedelta(days=2), state=SubscriptionState.EXPIRED)
    set_end(other, gym_today(gym) + timedelta(days=2))
    desk = GymMembershipFactory(gym=gym, role=Role.STAFF)
    GymMembershipFactory(gym=gym, role=Role.CLIENT, state=GymMembership.State.INVITED)
    hike = EventFactory(gym=gym)
    EventRegistrationFactory(gym=gym, event=hike, member=member)

    def who(**target):
        return {m.user.first_name for m in resolve(gym, Target(**target))}

    everyone = {m.pk for m in resolve(gym, Target(Audience.EVERYONE))}
    assert everyone == {member.pk, other.pk, student.pk, lapsed.pk, coach.pk, desk.pk}  # not admins or invitees
    assert who(audience=Audience.ACTIVE_MEMBERS) == {"Wanjiru", "Otieno", "Amani"}
    assert who(audience=Audience.EXPIRED_MEMBERS) == {"Juma"}
    assert who(audience=Audience.PLAN_CATEGORY, plan_category=PlanCategory.STUDENT) == {"Amani"}
    assert who(audience=Audience.EXPIRING, within_days=3) == {"Otieno"}
    assert who(audience=Audience.EVENT, event=hike) == {"Wanjiru"}
    assert {m.pk for m in resolve(gym, Target(Audience.STAFF))} == {coach.pk, desk.pk}


# --- Campaigns -------------------------------------------------------------------------------


def test_sending_a_message_now(gym, admin, member, other, coach, admin_a, pushed, django_capture_on_commit_callbacks):
    device(member)
    with django_capture_on_commit_callbacks(execute=True):
        res = admin.post(
            "/api/v1/campaigns/",
            {"audience": "everyone", "title": "Closed Saturday", "body": "We're closed on Jamhuri Day."},
            format="json",
        )
    assert res.status_code == 201, res.json()
    campaign = res.json()
    assert campaign["state"] == "sent" and campaign["recipients"] == 3
    assert campaign["audience_label"] == "Everyone: members and staff"
    assert campaign["created_by_name"]
    assert inbox(member) == inbox(other) == inbox(coach) == ["Closed Saturday"]
    assert not Notification.all_tenants.filter(user=admin_a).exists()
    assert len(pushed) == 1 and sms() == []


def test_sms_uses_the_allowance_and_skips_people_who_opted_out(gym, admin, member, other, settings):
    GymMembership.all_tenants.filter(pk=other.pk).update(campaign_sms=False)
    body = {"audience": "active_members", "title": "New class", "body": "Boxing starts Monday.", "sms": True}
    campaign = admin.post("/api/v1/campaigns/", body, format="json").json()
    assert sms(kind="campaign") == [(PHONE, "Ironworks: Boxing starts Monday.")]
    assert (campaign["sms_sent"], campaign["sms_segments"], campaign["sms_note"]) == (1, 1, "")

    allowance = admin.get("/api/v1/campaigns/allowance/").json()
    assert (allowance["used"], allowance["left"], allowance["allowance"]) == (1, 399, 400)
    assert allowance["month"] == str(gym_today(gym).replace(day=1))


def test_when_the_allowance_is_short_it_goes_by_inbox_and_push_only(gym, admin, member, other, settings):
    settings.CAMPAIGN_SMS_PER_MONTH = 1
    body = {"audience": "active_members", "title": "Hi", "body": "Hello", "sms": True}
    campaign = admin.post("/api/v1/campaigns/", body, format="json").json()
    assert campaign["sms_note"] == "Not enough SMS left this month: needed 2, 1 left."
    assert sms() == [] and campaign["recipients"] == 2


def test_failed_sms_dont_use_the_allowance(gym, member):
    OutboundMessage.all_tenants.create(
        gym=gym, channel=Channel.SMS, kind="campaign", recipient=PHONE, body="x", segments=3
    )
    failed = OutboundMessage.all_tenants.create(
        gym=gym, channel=Channel.SMS, kind="campaign", recipient=PHONE, body="x", segments=5
    )
    failed.mark_failed()
    failed.save()
    assert services.sms_allowance(gym).used == 3


def test_nobody_taking_sms_is_noted(gym, admin, member):
    GymMembership.all_tenants.filter(pk=member.pk).update(campaign_sms=False)
    body = {"audience": "active_members", "title": "Hi", "body": "Hello", "sms": True}
    assert admin.post("/api/v1/campaigns/", body, format="json").json()["sms_note"] == (
        "Nobody in this audience gets gym news by SMS."
    )


def test_scheduling_a_message_and_the_job_that_sends_it(gym, admin, member):
    later = timezone.now() + timedelta(hours=2)
    body = {"audience": "active_members", "title": "Tomorrow", "body": "Bring a towel.", "send_at": later.isoformat()}
    campaign = admin.post("/api/v1/campaigns/", body, format="json").json()
    assert campaign["state"] == "scheduled" and campaign["available_transitions"] == ["cancel"]
    assert inbox(member) == []

    assert services.send_due_campaigns() == 0
    assert services.send_due_campaigns(now=later + timedelta(minutes=1)) == 1
    assert inbox(member) == ["Tomorrow"]
    assert services.send_due_campaigns(now=later + timedelta(minutes=6)) == 0
    assert Campaign.all_tenants.get().state == CampaignState.SENT


def test_a_scheduled_message_can_be_cancelled(gym, admin, member):
    campaign = CampaignFactory(gym=gym)
    res = admin.post(f"/api/v1/campaigns/{campaign.pk}/transitions/cancel/", {"reason": ""}, format="json")
    assert res.json()["state"] == "cancelled"
    assert services.send_due_campaigns(now=timezone.now() + timedelta(days=2)) == 0
    assert not services.send_campaign(campaign)
    assert inbox(member) == []


def test_a_time_in_the_past_is_refused(gym, admin):
    earlier = timezone.now() - timedelta(hours=1)
    body = {"audience": "everyone", "title": "Hi", "body": "Hello", "send_at": earlier.isoformat()}
    res = admin.post("/api/v1/campaigns/", body, format="json")
    assert res.status_code == 400 and code(res) == "send-time-passed"


@pytest.mark.parametrize(
    ("extra", "field"),
    [
        ({"audience": "plan_category"}, "plan_category"),
        ({"audience": "expiring"}, "within_days"),
        ({"audience": "event"}, "event"),
    ],
)
def test_audiences_that_need_a_detail(gym, admin, extra, field):
    res = admin.post("/api/v1/campaigns/", {"title": "Hi", "body": "Hello", **extra}, format="json")
    assert res.status_code == 400 and field in res.json()["errors"]


def test_only_live_events_can_be_messaged(gym, admin):
    draft = EventFactory(gym=gym, state=EventState.DRAFT)
    body = {"audience": "event", "event": str(draft.pk), "title": "Hi", "body": "Hello"}
    res = admin.post("/api/v1/campaigns/", body, format="json")
    assert res.status_code == 400 and "event" in res.json()["errors"]


def test_details_for_other_audiences_are_dropped_and_labels_say_who(gym, admin, member):
    hike = EventFactory(gym=gym, title="Ngong Hills hike")
    EventRegistrationFactory(gym=gym, event=hike, member=member)
    cases = [
        ({"audience": "plan_category", "plan_category": "student"}, "Members on a student plan"),
        ({"audience": "expiring", "within_days": 7}, "Members whose plan ends within 7 days"),
        ({"audience": "event", "event": str(hike.pk), "within_days": 3}, "People going to Ngong Hills hike"),
    ]
    for target, label in cases:
        campaign = admin.post("/api/v1/campaigns/", {"title": "Hi", "body": "Hello", **target}, format="json").json()
        assert campaign["audience_label"] == label
    assert Campaign.all_tenants.get(audience="event").within_days is None
    assert Notification.all_tenants.get(campaign__audience="event").link == "/me/events"


def test_the_composer_counts_who_a_message_reaches(gym, admin, member, other, settings):
    GymMembership.all_tenants.filter(pk=other.pk).update(campaign_sms=False)
    res = admin.post(
        "/api/v1/campaigns/reach/", {"audience": "active_members", "body": "a" * 200}, format="json"
    ).json()
    assert (res["people"], res["by_sms"], res["sms_parts_each"], res["sms_parts"], res["sms_fits"]) == (
        2,
        1,
        2,
        2,
        True,
    )
    assert res["allowance"]["left"] == 400
    empty = admin.post("/api/v1/campaigns/reach/", {"audience": "staff"}, format="json").json()
    assert (empty["people"], empty["sms_parts_each"]) == (0, 0)


def test_only_admins_send_messages(gym, client_for, coach):
    res = client_for(coach.user, gym).post("/api/v1/campaigns/", {"audience": "everyone"}, format="json")
    assert res.status_code == 403


def test_campaigns_in_other_gyms_are_left_to_them(gym, member):
    elsewhere = GymFactory()
    with tenant_context.use_gym(elsewhere):
        CampaignFactory(gym=elsewhere, send_at=timezone.now() - timedelta(minutes=1))
    elsewhere.is_active = False
    elsewhere.save()
    assert services.send_due_campaigns() == 0


# --- Membership alerts -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("days", "state", "title", "by_sms"),
    [
        (7, None, "Your membership ends in 7 days", False),
        (2, None, "Your membership ends in 2 days", False),
        (1, None, "Your membership ends tomorrow", True),
        (0, None, "Your membership ends today", False),
        (-1, SubscriptionState.EXPIRED, "Your membership has ended", False),
        (-3, SubscriptionState.EXPIRED, "Your membership has ended", False),
    ],
)
def test_expiry_alerts(gym, member, days, state, title, by_sms):
    set_end(member, gym_today(gym) + timedelta(days=days), state=state)
    assert alerts.send_alerts(gym, now=at(gym, 9)) == 1
    assert inbox(member) == [title]
    assert bool(sms()) == by_sms
    if by_sms:
        assert "your membership ends tomorrow" in sms()[0][1] and "ironworks." in sms()[0][1]
    assert alerts.send_alerts(gym, now=at(gym, 15)) == 0  # once only


@pytest.mark.parametrize(("days", "state"), [(8, None), (-4, SubscriptionState.EXPIRED)])
def test_no_alert_too_early_or_long_after(gym, member, days, state):
    set_end(member, gym_today(gym) + timedelta(days=days), state=state)
    assert alerts.send_alerts(gym, now=at(gym, 9)) == 0


def test_alerts_wait_for_the_morning_and_stop_in_the_evening(gym, member):
    set_end(member, gym_today(gym) + timedelta(days=1))
    assert alerts.send_alerts(gym, now=at(gym, 7)) == 0
    assert alerts.send_alerts(gym, now=at(gym, 20)) == 0
    assert alerts.send_alerts(gym, now=at(gym, 8)) == 1


def test_renewing_starts_the_reminders_again(gym, member):
    set_end(member, gym_today(gym) + timedelta(days=3))
    alerts.send_alerts(gym, now=at(gym, 9))
    set_end(member, gym_today(gym) + timedelta(days=5))  # paid, then a later end date
    assert alerts.send_alerts(gym, now=at(gym, 9)) == 1


def test_alerts_skip_people_who_left(gym, member):
    set_end(member, gym_today(gym) + timedelta(days=1))
    GymMembership.all_tenants.filter(pk=member.pk).update(state=GymMembership.State.DEACTIVATED)
    assert alerts.send_alerts(gym, now=at(gym, 9)) == 0


def test_students_hear_about_their_next_plan(gym, plan, admin_a):
    student_plan = PlanFactory(
        gym=gym, name="Student", price_kes=2500, eligibility=PlanEligibility.STUDENT, graduates_to=plan
    )
    user = UserFactory(phone_number=PHONE)
    EligibilityFactory(gym=gym, user=user, valid_until=gym_today(gym) + timedelta(days=5))
    member = GymMembershipFactory(gym=gym, user=user)
    sub = subs.subscribe(gym=gym, by=admin_a, member=member, plan=student_plan)
    payments.record_payment(sub, by=admin_a, method=PaymentMethod.CASH, plan=None, period_count=1, amount_kes=2500)

    assert alerts.send_alerts(gym, now=at(gym, 9)) == 0  # renewal is weeks away
    set_end(member, gym_today(gym) + timedelta(days=10))
    assert alerts.send_alerts(gym, now=at(gym, 9)) == 1
    (notice,) = Notification.all_tenants.filter(kind=NotificationKind.GRADUATION)
    assert notice.title == f"From {gym_today(gym) + timedelta(days=11):%a %-d %b} you'll be on Standard"
    assert "Standard at KES 3,500" in notice.body
    assert alerts.send_alerts(gym, now=at(gym, 10)) == 0


def test_standard_members_get_no_plan_notice(gym, member):
    set_end(member, gym_today(gym) + timedelta(days=10))
    assert alerts.send_alerts(gym, now=at(gym, 9)) == 0


def test_the_alerts_job_runs_every_active_gym(gym, member):
    set_end(member, gym_today(gym) + timedelta(days=1))
    assert alerts.send_all_alerts(now=at(gym, 9)) == 1


# --- Schedule changes ------------------------------------------------------------------------


def soon(gym, days=2, hour=6):
    return at(gym, hour, days)


@pytest.fixture
def strength(gym, coach):
    return schedule.add(
        gym,
        schedule.Slot(ItemKind.CLASS, coach, 60, ClassTypeFactory(gym=gym, name="Strength")),
        starts_at=soon(gym),
        weekly=False,
    )


def test_the_coach_hears_about_a_new_class(gym, coach, strength):
    assert inbox(coach) == ["You're on Strength"]
    assert Notification.all_tenants.get(user=coach.user).body.endswith(", 60 minutes.")


def test_weekly_ones_say_which_day(gym, coach):
    desk = GymMembershipFactory(gym=gym, role=Role.STAFF)
    schedule.add(gym, schedule.Slot(ItemKind.SHIFT, desk, 240, None, "Floor shift"), starts_at=soon(gym), weekly=True)
    notice = Notification.all_tenants.get(user=desk.user)
    assert notice.kind == NotificationKind.SHIFT_CHANGE
    assert notice.body.startswith(f"{soon(gym):%A}s at 06:00, from ")


def test_cancelling_a_class_this_week_tells_members_and_the_coach(gym, admin, member, coach, strength):
    res = admin.post(f"/api/v1/schedule/{strength.pk}/transitions/cancel/", {"reason": "Coach unwell"}, format="json")
    assert res.status_code == 200
    title = f"Strength on {soon(gym):%a %-d %b, %H:%M} is cancelled"
    assert inbox(member) == [title]
    assert title in inbox(coach)
    assert Notification.all_tenants.get(user=member.user).body == "Coach unwell."
    assert Notification.all_tenants.get(user=member.user).link == "/me/classes"

    admin.post(f"/api/v1/schedule/{strength.pk}/transitions/reinstate/", {"reason": ""}, format="json")
    assert inbox(member)[0] == f"Strength on {soon(gym):%a %-d %b, %H:%M} is back on"


def test_a_class_weeks_away_only_tells_the_coach(gym, admin, member, coach):
    later = schedule.add(
        gym,
        schedule.Slot(ItemKind.CLASS, coach, 60, ClassTypeFactory(gym=gym, name="Yoga")),
        starts_at=soon(gym, days=20),
        weekly=False,
    )
    admin.post(f"/api/v1/schedule/{later.pk}/transitions/cancel/", {"reason": ""}, format="json")
    assert inbox(member) == []
    assert Notification.all_tenants.filter(user=coach.user, body="It's off, just this once.").exists()


def test_moving_a_class_or_changing_its_coach_says_what_changed(gym, member, coach, strength):
    other_coach = GymMembershipFactory(gym=gym, role=Role.INSTRUCTOR, user__first_name="Achieng")
    schedule.change(strength, scope="this", starts_at=soon(gym, hour=7), person=other_coach, minutes=45)
    notice = Notification.all_tenants.filter(user=member.user).get()
    assert notice.title == f"Strength on {soon(gym):%a %-d %b, %H:%M} has changed"
    assert notice.body == (
        f"It now starts {soon(gym, hour=7):%a %-d %b, %H:%M}. It now runs 45 minutes. It's now with Achieng."
    )
    assert notice.title in inbox(coach) and notice.title in inbox(other_coach)

    schedule.change(strength, scope="this", class_type=ClassTypeFactory(gym=gym, name="HIIT"))
    assert Notification.all_tenants.filter(user=member.user).first().body == "It's now HIIT."


def test_a_change_that_changes_nothing_says_nothing(gym, member, strength):
    schedule.change(strength, scope="this")
    assert inbox(member) == []


def test_changing_a_cancelled_class_says_nothing(gym, member, coach, strength):
    strength.cancel(by=None)
    strength.save()
    schedule.change(strength, scope="this", minutes=30)
    assert inbox(member) == []


def test_changing_every_week_and_stopping(gym, member, coach):
    first = schedule.add(
        gym,
        schedule.Slot(ItemKind.CLASS, coach, 60, ClassTypeFactory(gym=gym, name="Boxing")),
        starts_at=soon(gym),
        weekly=True,
    )
    moved = schedule.change(first, scope="following", starts_at=soon(gym, hour=8))
    notice = Notification.all_tenants.filter(user=member.user).get()
    assert notice.title == f"Boxing on {soon(gym):%A}s changes from {first.occurs_on:%a %-d %b}"
    assert notice.body == "It now starts 08:00."

    unchanged = schedule.change(moved, scope="following")
    assert Notification.all_tenants.filter(user=member.user).count() == 1

    schedule.stop_repeating(unchanged)
    assert inbox(member)[0] == f"Boxing on {soon(gym):%A}s stops from {unchanged.occurs_on:%a %-d %b}"


def test_shift_changes_go_only_to_the_person(gym, member):
    desk = GymMembershipFactory(gym=gym, role=Role.STAFF)
    shift = schedule.add(
        gym, schedule.Slot(ItemKind.SHIFT, desk, 240, None, "Floor shift"), starts_at=soon(gym), weekly=False
    )
    schedule.cancel(shift, by=None)
    assert inbox(member) == []
    assert Notification.all_tenants.filter(user=desk.user).first().title.startswith("Floor shift on ")


# --- Event changes ---------------------------------------------------------------------------


@pytest.fixture
def hike(gym, member):
    event = EventFactory(gym=gym, title="Ngong Hills hike", location="Ngong gate")
    EventRegistrationFactory(gym=gym, event=event, member=member)
    return event


def test_moving_an_event_tells_who_is_going(gym, hike, member, other):
    events.change_event(hike, starts_at=hike.starts_at + timedelta(hours=1), ends_at=hike.ends_at + timedelta(hours=1))
    notice = Notification.all_tenants.get()
    assert (notice.user, notice.title, notice.link) == (member.user, "Ngong Hills hike has changed", "/me/events")
    assert notice.body.startswith("It's now ") and notice.body.endswith(" at Ngong gate.")

    events.change_event(hike, location="")
    assert Notification.all_tenants.filter(user=member.user).first().body.endswith(".")
    events.change_event(hike, capacity=40, description="Bring water.")
    assert Notification.all_tenants.count() == 2  # nothing people need to act on


def test_editing_a_draft_tells_nobody(gym, member):
    draft = EventFactory(gym=gym, state=EventState.DRAFT)
    events.change_event(draft, location="Karura")
    assert not Notification.all_tenants.exists()


def test_cancelling_an_event_tells_who_is_going(gym, hike, member, admin_a):
    events.cancel_event(hike, by=admin_a, reason="Heavy rain")
    notice = Notification.all_tenants.get(kind=NotificationKind.EVENT_CANCELLED)
    assert (notice.user, notice.title, notice.body) == (member.user, "Ngong Hills hike is cancelled", "Heavy rain.")

    paid = EventFactory(gym=gym, title="Workshop", price_kes=500)
    EventRegistrationFactory(gym=gym, event=paid, member=member)
    events.cancel_event(paid, by=admin_a, reason="Coach away.")
    assert Notification.all_tenants.get(title="Workshop is cancelled").body == (
        "Coach away. Anyone who paid gets their money back."
    )


# --- Housekeeping ----------------------------------------------------------------------------


def test_mark_read_skips_ones_already_read(gym, member):
    items = services.notify(gym=gym, users=[member.user], kind=NotificationKind.CAMPAIGN, title="t", body="b")
    assert services.mark_read(items) == 1
    items[0].refresh_from_db()
    assert services.mark_read(items) == 0


def test_campaign_sms_parts_are_recorded(gym, admin, member):
    admin.post(
        "/api/v1/campaigns/",
        {"audience": "active_members", "title": "Long", "body": "a" * 200, "sms": True},
        format="json",
    )
    total = OutboundMessage.all_tenants.aggregate(total=Sum("segments"))["total"]
    assert total == 2 == Campaign.all_tenants.get().sms_segments
