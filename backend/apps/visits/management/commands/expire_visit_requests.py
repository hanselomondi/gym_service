"""Close new visit requests whose day has passed without an answer, in every gym.

Run daily, shortly after midnight gym time. Safe to run more than once. Sends nothing.
"""

from django.core.management.base import BaseCommand

from apps.tenancy.models import Gym
from apps.visits.services import expire_due


class Command(BaseCommand):
    help = "Expire unanswered visit requests whose day has passed (all gyms)."

    def handle(self, *args, **options):
        total = 0
        for gym in Gym.objects.filter(is_active=True):
            count = expire_due(gym)
            total += count
            if count:
                self.stdout.write(f"{gym.slug}: {count} expired")
        self.stdout.write(self.style.SUCCESS(f"Expired {total} visit request(s)."))
