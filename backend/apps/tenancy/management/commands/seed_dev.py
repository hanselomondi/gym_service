"""Create two demo gyms and their people for local and dev environments.

Usernames match the users in infra/keycloak/realm-gym-dev.json, so logging in
through Keycloak links to these rows on first login.
"""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.identity import IdentityProviderError, NewLogin, get_identity_provider
from apps.accounts.models import User
from apps.core import tenant_context
from apps.payments import services as payments
from apps.payments.models import MpesaAccount, PaymentMethod
from apps.subscriptions import services as subscriptions
from apps.subscriptions.models import Plan, PlanCategory, PlanEligibility, Subscription
from apps.tenancy.models import Gym, GymMembership, Role
from apps.visits import services as visits
from apps.visits.models import VisitRequest, VisitState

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
    ("ironworks-desk", "Grace", "Wambui", "ironworks", Role.STAFF),
    ("kilimani-admin", "Fatuma", "Hassan", "kilimani", Role.ADMIN),
    ("member", "Wanjiku", "Kamau", "ironworks", Role.CLIENT),
    ("member", "Wanjiku", "Kamau", "kilimani", Role.CLIENT),
]


# People added after the realm file was first imported. seed_dev creates their Keycloak logins
# (with the demo password) so existing local setups get them without resetting Keycloak.
LOGINS_NOT_IN_REALM_FILE = {"ironworks-desk"}
DEMO_PASSWORD = "dev-password-1"  # noqa: S105 - the public demo password, as in the realm file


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
        self._seed_logins()
        self._seed_plans(gyms["ironworks"])
        self._seed_visits(gyms["ironworks"])
        self.stdout.write(self.style.SUCCESS("Seeded demo gyms: ironworks, kilimani"))

    def _seed_visits(self, gym: Gym) -> None:
        """A few visit requests in different states. Nobody is texted."""
        with tenant_context.use_gym(gym):
            if VisitRequest.objects.exists():
                return
            today = visits.gym_today(gym)
            evening = datetime.combine(today + timedelta(days=1), time(18, 0), tzinfo=ZoneInfo(gym.timezone))
            VisitRequest.objects.create(
                gym=gym, name="Kevin Odhiambo", phone_number="+254711222333", preferred_day=today, part_of_day="evening"
            )
            waiting = VisitRequest.objects.create(
                gym=gym, name="Mercy Njeri", phone_number="+254722333444", preferred_day=today, part_of_day="morning"
            )
            VisitRequest.objects.filter(pk=waiting.pk).update(created_at=timezone.now() - timedelta(hours=30))
            VisitRequest.objects.create(
                gym=gym,
                name="Daniel Kiprop",
                phone_number="+254733444555",
                preferred_day=today + timedelta(days=1),
                part_of_day="evening",
                state=VisitState.CONFIRMED,
                visit_at=evening,
            )
            VisitRequest.objects.create(
                gym=gym,
                name="Aisha Mohamed",
                phone_number="+254744555666",
                preferred_day=today - timedelta(days=1),
                part_of_day="afternoon",
                state=VisitState.VISITED,
                visit_at=evening - timedelta(days=2),
            )
        self.stdout.write("visits           ironworks  2 new, 1 booked, 1 visited")

    def _seed_logins(self) -> None:
        provider = get_identity_provider()
        for username, first, last, *_ in PEOPLE:
            if username not in LOGINS_NOT_IN_REALM_FILE:
                continue
            try:
                subject = provider.create_user(
                    NewLogin(username=username, first_name=first, last_name=last, email=f"{username}@example.com")
                )
                provider.set_password(subject, DEMO_PASSWORD)
            except IdentityProviderError as exc:
                self.stderr.write(f"Couldn't create the {username} login in Keycloak ({exc}); sign-in won't work.")

    def _seed_plans(self, gym: Gym) -> None:
        """Ironworks' plans, its M-Pesa account (sandbox), and a month `member` paid in cash."""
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
                admin = GymMembership.objects.get(user__username="ironworks-admin").user
                payments.record_payment(
                    sub,
                    by=admin,
                    method=PaymentMethod.CASH,
                    plan=None,
                    period_count=1,
                    amount_kes=plans["Standard"].price_kes,
                )
            self.stdout.write(f"plans            ironworks  {', '.join(plans)}")

            # Safaricom's public sandbox Paybill. With MPESA_GATEWAY=fake (the default) the keys
            # don't matter; with "daraja" they must be your sandbox app's keys.
            if not MpesaAccount.objects.exists():
                MpesaAccount.objects.create(
                    gym=gym,
                    shortcode="174379",
                    passkey="bfb279f9aa9bdbcf158e97dd71a467cd2e0c893059b10f78e6b72ada1ed2c919",
                    consumer_key=settings.DARAJA_SANDBOX_CONSUMER_KEY or "not-set",
                    consumer_secret=settings.DARAJA_SANDBOX_CONSUMER_SECRET or "not-set",
                )
            self.stdout.write(f"m-pesa           ironworks  sandbox Paybill 174379 ({settings.MPESA_GATEWAY} gateway)")
