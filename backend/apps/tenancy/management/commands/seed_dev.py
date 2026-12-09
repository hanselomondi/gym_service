"""Create two demo gyms and their people for local and dev environments.

Usernames match the users in infra/keycloak/realm-gym-dev.json, so logging in
through Keycloak links to these rows on first login.
"""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.models import User
from apps.core import tenant_context
from apps.tenancy.models import Gym, GymMembership, Role

PEOPLE = [
    # username, first, last, gym slug, role
    ("ironworks-admin", "Achieng", "Otieno", "ironworks", Role.ADMIN),
    ("ironworks-coach", "Brian", "Mwangi", "ironworks", Role.INSTRUCTOR),
    ("kilimani-admin", "Fatuma", "Hassan", "kilimani", Role.ADMIN),
    ("member", "Wanjiku", "Kamau", "ironworks", Role.CLIENT),
    ("member", "Wanjiku", "Kamau", "kilimani", Role.CLIENT),
]


class Command(BaseCommand):
    help = "Create demo gyms and people (never in prod)."

    @transaction.atomic
    def handle(self, *args, **options):
        if settings.APP_ENV == "prod":
            raise CommandError("seed_dev must not run in prod.")

        profiles = {
            "ironworks": {
                "name": "Ironworks Gym",
                "tagline": "Strength floor, coached classes and a crew that shows up at 6 am.",
                "address": "Ngong Road, Nairobi",
                "phone": "+254700000001",
                "opening_hours": "Mon – Sat 5 am – 10 pm\nSun 7 am – 2 pm",
            },
            "kilimani": {
                "name": "Kilimani Fitness",
                "tagline": "A neighbourhood gym for every level.",
                "address": "Argwings Kodhek Road, Nairobi",
                "phone": "+254700000002",
                "opening_hours": "Mon – Fri 6 am – 9 pm\nSat – Sun 8 am – 4 pm",
            },
        }
        gyms = {}
        for slug, profile in profiles.items():
            gym, _ = Gym.objects.get_or_create(slug=slug, defaults=profile)
            for field, value in profile.items():  # fill blanks on gyms seeded before these fields existed
                if not getattr(gym, field):
                    setattr(gym, field, value)
            gym.save()
            gyms[slug] = gym
        for username, first, last, slug, role in PEOPLE:
            user, _ = User.objects.get_or_create(
                username=username,
                defaults={"first_name": first, "last_name": last, "email": f"{username}@example.com"},
            )
            with tenant_context.use_gym(gyms[slug]):
                membership, created = GymMembership.objects.get_or_create(user=user, defaults={"role": role})
                if created:
                    membership.activate(reason="seed_dev")
                    membership.save()
            self.stdout.write(f"{username:16} {slug:10} {role}")
        self.stdout.write(self.style.SUCCESS("Seeded demo gyms: ironworks, kilimani"))
