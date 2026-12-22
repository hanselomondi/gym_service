"""Run every scheduled job: one command, run every few minutes.

The jobs are idempotent and cheap (a filtered query per gym), so each run does all of them
instead of keeping separate schedules. That also makes the daily ones timezone-proof: a
gym's memberships expire within minutes of its own midnight, wherever it is.

    python manage.py run_scheduled_jobs              # once (Render Cron Job, every 5 minutes)
    python manage.py run_scheduled_jobs --every 300  # forever, for the Docker stack

A Postgres advisory lock stops two runs overlapping. A job that fails is logged (and reaches
Sentry); the others still run, and the command then exits non-zero so the run shows as failed.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from apps.messaging.services import deliver_queued
from apps.notifications.alerts import send_all_alerts
from apps.notifications.services import send_due_campaigns
from apps.payments.services import check_stale_payments
from apps.scheduling import services as scheduling
from apps.subscriptions import services as subscriptions
from apps.tenancy.models import Gym
from apps.visits import services as visits

logger = logging.getLogger(__name__)

# Any constant; it names this lock among the database's advisory locks.
LOCK_ID = 7_201_904


def _per_gym(expire: Callable[[Gym], int]) -> Callable[[], int]:
    def run() -> int:
        return sum(expire(gym) for gym in Gym.objects.filter(is_active=True))

    return run


# name, job returning how many things it changed
JOBS: list[tuple[str, Callable[[], int]]] = [
    ("expire_subscriptions", _per_gym(subscriptions.expire_due)),
    ("expire_visit_requests", _per_gym(visits.expire_due)),
    ("check_payments", check_stale_payments),
    ("extend_schedules", scheduling.extend_all),
    ("send_due_campaigns", send_due_campaigns),
    ("send_alerts", send_all_alerts),
    ("deliver_queued", deliver_queued),
]


class Command(BaseCommand):
    help = "Run all scheduled jobs (expiry, M-Pesa checks, schedules, campaigns, alerts, message delivery)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--every",
            type=int,
            metavar="SECONDS",
            help="Keep running, once every SECONDS (for the Docker stack). Default: run once.",
        )

    def handle(self, *args, every: int | None = None, **options):
        if every is None:
            if not self.run_once():
                raise CommandError("A scheduled job failed; see the log above.")
            return
        while True:
            self.run_once()  # a failure is logged; the loop carries on
            time.sleep(every)

    def run_once(self) -> bool:
        """Run each job once. False if any of them failed."""
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_lock(%s)", [LOCK_ID])
            (locked,) = cursor.fetchone()
        if not locked:
            self.stdout.write("Another run is still going; skipped.")
            return True
        try:
            ok = True
            for name, job in JOBS:
                try:
                    count = job()
                except Exception:
                    ok = False
                    logger.exception("Scheduled job %s failed", name)
                    self.stderr.write(f"{name}: failed")
                else:
                    self.stdout.write(f"{name}: {count}")
            return ok
        finally:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_unlock(%s)", [LOCK_ID])
