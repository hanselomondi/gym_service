"""Management commands: the scheduled jobs, the local outbox and the demo seed."""

from __future__ import annotations

import contextlib
from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import CommandError, call_command
from django.utils import timezone

from apps.accounts.models import User
from apps.core import tenant_context
from apps.events.models import Event, EventRegistration
from apps.messaging.models import Channel, OutboundMessage
from apps.payments.gateways import FakeMpesaGateway
from apps.payments.models import Payment, PaymentState
from apps.scheduling.models import ClassType, ScheduleItem, Series
from apps.subscriptions import services as subscription_services
from apps.subscriptions.models import Subscription, SubscriptionState
from apps.tenancy.models import Gym, GymMembership
from apps.visits.models import VisitRequest

from .factories import MpesaAccountFactory, PlanFactory, SubscriptionFactory

pytestmark = pytest.mark.django_db


def run(*args, **options) -> str:
    out = StringIO()
    call_command(*args, stdout=out, **options)
    return out.getvalue()


# --- expire_subscriptions ----------------------------------------------------------------


def test_expire_subscriptions_expires_the_ones_that_ended(gym_a, gym_b):
    today = subscription_services.gym_today(gym_a)
    ended = SubscriptionFactory(gym=gym_a, state=SubscriptionState.ACTIVE, ends_on=today - timedelta(days=1))
    current = SubscriptionFactory(gym=gym_a, state=SubscriptionState.ACTIVE, ends_on=today)

    out = run("expire_subscriptions")

    assert "ironworks: 1 expired" in out
    assert "Expired 1 subscription(s)." in out
    assert Subscription.all_tenants.get(pk=ended.pk).state == SubscriptionState.EXPIRED
    assert Subscription.all_tenants.get(pk=current.pk).state == SubscriptionState.ACTIVE
    assert "Expired 0 subscription(s)." in run("expire_subscriptions")  # safe to run again


def test_expiring_skips_one_changed_while_waiting_for_its_lock(gym_a, monkeypatch):
    today = subscription_services.gym_today(gym_a)
    sub = SubscriptionFactory(gym=gym_a, state=SubscriptionState.ACTIVE, ends_on=today - timedelta(days=1))
    real_atomic = subscription_services.transaction.atomic

    @contextlib.contextmanager
    def renewed_meanwhile():
        # Another request paid for it between the list and the lock.
        Subscription.all_tenants.filter(pk=sub.pk).update(ends_on=today + timedelta(days=30))
        with real_atomic():
            yield

    monkeypatch.setattr(subscription_services.transaction, "atomic", renewed_meanwhile)

    assert subscription_services.expire_due(gym_a) == 0
    assert Subscription.all_tenants.get(pk=sub.pk).state == SubscriptionState.ACTIVE


# --- check_payments ----------------------------------------------------------------------


def test_check_payments_settles_stale_prompts(gym_a, monkeypatch):
    from apps.payments import services as payments

    monkeypatch.setattr(FakeMpesaGateway, "ANSWER_AFTER", timedelta(0))
    with tenant_context.use_gym(gym_a):
        MpesaAccountFactory(gym=gym_a)
        sub = SubscriptionFactory(gym=gym_a, plan=PlanFactory(gym=gym_a))
        payment = payments.request_prompt(sub, by=None, plan=None, period_count=1, phone_number="+254712345678")
    Payment.all_tenants.filter(pk=payment.pk).update(created_at=timezone.now() - timedelta(minutes=2))

    assert "Checked 1 pending payment(s)." in run("check_payments")
    assert Payment.all_tenants.get(pk=payment.pk).state == PaymentState.PAID


# --- outbox ------------------------------------------------------------------------------


@pytest.fixture
def messages(gym_a):
    OutboundMessage.all_tenants.create(gym=gym_a, channel=Channel.SMS, recipient="+254712345678", body="Your link")
    OutboundMessage.all_tenants.create(gym=gym_a, channel=Channel.EMAIL, recipient="amina@example.com", body="Hi")


def test_outbox_lists_the_latest_messages(messages):
    out = run("outbox")

    assert "sms   queued to +254712345678" in out
    assert "email queued to amina@example.com" in out
    assert "  Your link" in out


def test_outbox_filters_by_phone_or_email(messages):
    assert run("outbox", "--to", "0712 345 678", "--body-only") == "Your link\n"
    assert run("outbox", "--to", "Amina@Example.com", "--body-only", "--last", "1") == "Hi\n"


def test_outbox_never_runs_in_prod(settings):
    settings.APP_ENV = "prod"
    with pytest.raises(CommandError, match="must not run in prod"):
        call_command("outbox")


# --- seed_dev ----------------------------------------------------------------------------


def test_seed_dev_creates_the_demo_gyms_once(db):
    out = run("seed_dev")
    run("seed_dev")  # safe to run again

    assert "Seeded demo gyms: ironworks, kilimani" in out
    assert set(Gym.objects.values_list("slug", flat=True)) == {"ironworks", "kilimani"}
    assert User.objects.filter(username="member").count() == 1
    assert GymMembership.all_tenants.filter(user__username="member").count() == 2
    ironworks = Gym.objects.get(slug="ironworks")
    # 4 demo requests, plus the newest demo member's visit, now Joined.
    assert VisitRequest.all_tenants.filter(gym=ironworks).count() == 5
    joined = VisitRequest.all_tenants.get(gym=ironworks, state="joined")
    assert joined.membership.user.username.startswith("demo-")
    assert Subscription.all_tenants.get(holder__username="member").state == SubscriptionState.ACTIVE
    # A year of history for the dashboard, created once.
    assert User.objects.filter(username__startswith="demo-").count() == 48
    assert Payment.all_tenants.filter(gym=ironworks, state="pending", method="mpesa_prompt").count() == 1
    # Class types and a weekly timetable, created once; 19 weekly series, 12 weeks each.
    assert ClassType.all_tenants.filter(gym=ironworks).count() == 4
    assert Series.all_tenants.filter(gym=ironworks).count() == 19
    assert ScheduleItem.all_tenants.filter(gym=ironworks).count() >= 19 * 12
    # Events, created once: a featured challenge, a paid hike with six going, a draft, a past one.
    events = {e.title: e for e in Event.all_tenants.filter(gym=ironworks)}
    assert len(events) == 4
    hike = events["Ngong Hills hike"]
    assert EventRegistration.all_tenants.filter(event=hike, state="going").count() == 6
    assert Payment.all_tenants.filter(registration__event=hike, state="paid").count() == 6
    assert sum(e.is_featured for e in events.values()) == 1
    assert "events           ironworks  challenge, hike (6 going), draft, past" in out


def test_seed_dev_fills_blanks_on_gyms_seeded_earlier(db):
    Gym.objects.create(slug="ironworks", name="Ironworks Gym")

    run("seed_dev")

    assert Gym.objects.get(slug="ironworks").address == "Ngong Road, Nairobi"


def test_seed_dev_says_when_keycloak_is_down(db, monkeypatch):
    from apps.accounts.identity import FakeIdentityProvider, IdentityProviderError

    def down(self, login):
        raise IdentityProviderError("refused")

    monkeypatch.setattr(FakeIdentityProvider, "create_user", down)
    err = StringIO()

    call_command("seed_dev", stdout=StringIO(), stderr=err)

    assert "Couldn't create the ironworks-desk login in Keycloak (refused)" in err.getvalue()


def test_seed_dev_never_runs_in_prod(settings):
    settings.APP_ENV = "prod"
    with pytest.raises(CommandError, match="must not run in prod"):
        call_command("seed_dev")
