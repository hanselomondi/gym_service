"""Settle M-Pesa prompts whose callback hasn't arrived, in every gym.

Asks M-Pesa about each prompt still pending after a minute, and gives up on ones nobody
answered within ten minutes. Run every few minutes. Safe to run more than once.
"""

from django.core.management.base import BaseCommand

from apps.payments.services import check_stale_payments


class Command(BaseCommand):
    help = "Check pending M-Pesa prompts with M-Pesa (all gyms)."

    def handle(self, *args, **options):
        count = check_stale_payments()
        self.stdout.write(self.style.SUCCESS(f"Checked {count} pending payment(s)."))
