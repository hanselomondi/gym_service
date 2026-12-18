"""Mark subscriptions whose last paid day has passed as expired, in every gym.

Run daily, shortly after midnight gym time. Safe to run more than once. Door access
doesn't depend on it (access checks the paid dates), but lists and reports do.
"""

from django.core.management.base import BaseCommand

from apps.subscriptions.services import expire_due
from apps.tenancy.models import Gym


class Command(BaseCommand):
    help = "Expire subscriptions whose last paid day has passed (all gyms)."

    def handle(self, *args, **options):
        total = 0
        for gym in Gym.objects.filter(is_active=True):
            count = expire_due(gym)
            total += count
            if count:
                self.stdout.write(f"{gym.slug}: {count} expired")
        self.stdout.write(self.style.SUCCESS(f"Expired {total} subscription(s)."))
