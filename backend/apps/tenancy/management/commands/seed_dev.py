"""Create two demo gyms and their people for local and dev environments.

Usernames match the users in infra/keycloak/realm-gym-dev.json, so logging in
through Keycloak links to these rows on first login.
"""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.accounts.models import User
from apps.core import tenant_context
from apps.subscriptions import services as subscriptions
from apps.subscriptions.models import Plan, PlanCategory, PlanEligibility, Subscription
from apps.tenancy.models import Gym, GymMembership, Role

PLANS = [
    # name, category, months or (count, unit), price, seats, description
    ("Standard", PlanCategory.STANDARD, (1, "month"), 3500, 1, "Full gym floor and every class."),
    ("Student", PlanCategory.STUDENT, (1, "month"), 2500, 1, "Students and under-25s, with a valid ID."),
    ("Family of 4", PlanCategory.FAMILY, (1, "month"), 9000, 4, "Up to four people on one membership."),
    ("Day pass", PlanCategory.OTHER, (1, "day"), 500, 1, "One visit, any time we're open."),
]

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
        self._seed_plans(gyms["ironworks"])
        self.stdout.write(self.style.SUCCESS("Seeded demo gyms: ironworks, kilimani"))

    def _seed_plans(self, gym: Gym) -> None:
        """Ironworks' plans, and a paid month for `member` so the member home has data."""
        with tenant_context.use_gym(gym):
            plans = {}
            for name, category, (count, unit), price, seats, description in PLANS:
                plans[name], _ = Plan.objects.get_or_create(
                    name=name,
                    defaults={
                        "category": category,
                        "duration_count": count,
                        "duration_unit": unit,
                        "price_kes": price,
                        "max_seats": seats,
                        "description": description,
                    },
                )
            student = plans["Student"]
            if not student.eligibility:
                student.eligibility = PlanEligibility.STUDENT
                student.graduates_to = plans["Standard"]
                student.save()

            member = GymMembership.objects.get(user__username="member")
            if not Subscription.objects.filter(holder=member.user).exists():
                sub = subscriptions.subscribe(gym=gym, by=None, member=member, plan=plans["Standard"])
                subscriptions.add_period(sub, reason="seed_dev")
            self.stdout.write(f"plans            ironworks  {', '.join(plans)}")
