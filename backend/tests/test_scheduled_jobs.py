"""run_scheduled_jobs: every scheduled job in one run, never two runs at once."""

from __future__ import annotations

from datetime import timedelta
from io import StringIO

import psycopg
import pytest
from django.core.management import CommandError, call_command
from django.db import connection
from django.utils import timezone

from apps.core.management.commands import run_scheduled_jobs
from apps.payments.gateways import FakeMpesaGateway
from apps.payments.models import Payment, PaymentState
from apps.subscriptions.models import Subscription, SubscriptionState
from apps.subscriptions.services import gym_today
from apps.visits.models import VisitRequest, VisitState

from .factories import MpesaAccountFactory, PlanFactory, SubscriptionFactory, VisitRequestFactory

pytestmark = pytest.mark.django_db


def run(*args) -> tuple[str, str]:
    out, err = StringIO(), StringIO()
    call_command("run_scheduled_jobs", *args, stdout=out, stderr=err)
    return out.getvalue(), err.getvalue()


@pytest.fixture
def due(gym_a, monkeypatch):
    """One of each thing a run should settle: an ended membership, an unanswered visit
    request whose day has passed, and an M-Pesa prompt nobody answered."""
    from apps.core import tenant_context
    from apps.payments import services as payments

    today = gym_today(gym_a)
    sub = SubscriptionFactory(gym=gym_a, state=SubscriptionState.ACTIVE, ends_on=today - timedelta(days=1))
    visit = VisitRequestFactory(gym=gym_a, preferred_day=today - timedelta(days=1))
    monkeypatch.setattr(FakeMpesaGateway, "ANSWER_AFTER", timedelta(0))
    with tenant_context.use_gym(gym_a):
        MpesaAccountFactory(gym=gym_a)
        prompt = payments.request_prompt(
            SubscriptionFactory(gym=gym_a, plan=PlanFactory(gym=gym_a)),
            by=None,
            plan=None,
            period_count=1,
            phone_number="+254712345678",
        )
    Payment.all_tenants.filter(pk=prompt.pk).update(created_at=timezone.now() - timedelta(minutes=2))
    return sub, visit, prompt


def test_one_run_does_every_job(due):
    sub, visit, prompt = due

    out, _ = run()

    assert out.splitlines() == [
        "expire_subscriptions: 1",
        "expire_visit_requests: 1",
        "check_payments: 1",
        "extend_schedules: 0",
        "send_due_campaigns: 0",
        "send_alerts: 0",
        "deliver_queued: 0",
    ]
    assert Subscription.all_tenants.get(pk=sub.pk).state == SubscriptionState.EXPIRED
    assert VisitRequest.all_tenants.get(pk=visit.pk).state == VisitState.EXPIRED
    assert Payment.all_tenants.get(pk=prompt.pk).state == PaymentState.PAID
    # Safe to run again: nothing left to do.
    assert [line.rsplit(" ", 1)[1] for line in run()[0].splitlines()] == ["0"] * 7


def test_inactive_gyms_are_left_alone(gym_a):
    gym_a.is_active = False
    gym_a.save()
    sub = SubscriptionFactory(gym=gym_a, state=SubscriptionState.ACTIVE, ends_on=gym_today(gym_a) - timedelta(days=1))

    run()

    assert Subscription.all_tenants.get(pk=sub.pk).state == SubscriptionState.ACTIVE


def test_a_failing_job_doesnt_stop_the_others(due, monkeypatch, caplog):
    sub, visit, _ = due

    def broken():
        raise RuntimeError("M-Pesa is down")

    jobs = [("check_payments", broken), *run_scheduled_jobs.JOBS[:2]]
    monkeypatch.setattr(run_scheduled_jobs, "JOBS", jobs)
    err = StringIO()

    with pytest.raises(CommandError, match="A scheduled job failed"):
        call_command("run_scheduled_jobs", stdout=StringIO(), stderr=err)

    assert "check_payments: failed" in err.getvalue()
    assert "Scheduled job check_payments failed" in caplog.text  # logged, so it reaches Sentry
    assert Subscription.all_tenants.get(pk=sub.pk).state == SubscriptionState.EXPIRED
    assert VisitRequest.all_tenants.get(pk=visit.pk).state == VisitState.EXPIRED


def test_a_run_is_skipped_while_another_holds_the_lock(due):
    sub, *_ = due
    params = connection.get_connection_params()
    with psycopg.connect(**params) as other:
        other.execute("SELECT pg_advisory_lock(%s)", [run_scheduled_jobs.LOCK_ID])

        out, _ = run()

        assert out == "Another run is still going; skipped.\n"
        assert Subscription.all_tenants.get(pk=sub.pk).state == SubscriptionState.ACTIVE

    # The other run ended (its connection closed), so the next run goes ahead.
    assert run()[0].startswith("expire_subscriptions: 1")


def test_every_keeps_running_and_survives_a_failed_run(monkeypatch):
    calls = []

    def run_once(self):
        calls.append("run")
        return len(calls) != 1  # the first run fails; the loop carries on

    def sleep(seconds):
        calls.append(f"sleep {seconds}")
        if len(calls) == 4:
            raise KeyboardInterrupt  # stop the endless loop

    monkeypatch.setattr(run_scheduled_jobs.Command, "run_once", run_once)
    monkeypatch.setattr(run_scheduled_jobs.time, "sleep", sleep)

    with pytest.raises(KeyboardInterrupt):
        run("--every", "300")

    assert calls == ["run", "sleep 300", "run", "sleep 300"]
