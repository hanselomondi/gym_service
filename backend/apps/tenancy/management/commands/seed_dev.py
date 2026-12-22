"""Create two demo gyms and their people for local and dev environments.

Usernames match the users in infra/keycloak/realm-gym-dev.json, so logging in
through Keycloak links to these rows on first login.
"""

import random
import string
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.identity import IdentityProviderError, NewLogin, get_identity_provider
from apps.accounts.models import User
from apps.core import tenant_context
from apps.events.models import Event, EventRegistration, EventState, RegistrationState
from apps.inventory import services as inventory
from apps.inventory.models import Equipment, EquipmentArea
from apps.payments import services as payments
from apps.payments.models import MpesaAccount, Payment, PaymentMethod, PaymentPurpose, PaymentState
from apps.scheduling import services as schedule
from apps.scheduling.models import ClassType, ItemKind
from apps.subscriptions import services as subscriptions
from apps.subscriptions.models import (
    Dependant,
    Plan,
    PlanCategory,
    PlanEligibility,
    Seat,
    Subscription,
    SubscriptionPeriod,
    SubscriptionState,
)
from apps.subscriptions.services import has_access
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

CLASS_TYPES = [
    # name, minutes, description
    ("Strength", 60, "Coached barbell work in small groups. All levels."),
    ("HIIT", 45, "Short, hard intervals. Bring water."),
    ("Boxing", 60, "Pads, footwork and conditioning. Gloves to borrow."),
    ("Mobility", 45, "Stretching and control for stiff hips and backs."),
]

WEEK = [
    # kind, class type or shift title, username, weekdays (Mon = 0), start, minutes
    (ItemKind.CLASS, "Strength", "ironworks-coach", [0, 2, 4], time(6, 0), 60),
    (ItemKind.CLASS, "HIIT", "ironworks-coach", [1, 3], time(18, 30), 45),
    (ItemKind.CLASS, "HIIT", "ironworks-coach", [5], time(8, 0), 60),
    (ItemKind.CLASS, "Boxing", "ironworks-admin", [1, 3], time(7, 0), 60),
    (ItemKind.CLASS, "Mobility", "ironworks-admin", [6], time(9, 0), 45),
    (ItemKind.SHIFT, "Front desk", "ironworks-desk", [0, 1, 2, 3, 4], time(5, 0), 480),
    (ItemKind.SHIFT, "Floor shift", "ironworks-coach", [0, 2, 4], time(5, 30), 240),
    (ItemKind.SHIFT, "Floor shift", "ironworks-coach", [1, 3], time(17, 0), 240),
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
DEMO_FIRST_NAMES = ["Amina", "Brian", "Cynthia", "David", "Esther", "Felix", "Joy", "Kevin", "Lilian", "Moses"]
DEMO_LAST_NAMES = ["Achieng", "Kariuki", "Mutua", "Njoroge", "Ochieng", "Wafula", "Chebet", "Mwende"]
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
        self._seed_schedule(gyms["ironworks"])
        self._seed_history(gyms["ironworks"])
        self._seed_events(gyms["ironworks"])
        self._seed_inventory(gyms["ironworks"])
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

    def _seed_schedule(self, gym: Gym) -> None:
        """Class types, and a week of classes and shifts repeating from the next one on."""
        with tenant_context.use_gym(gym):
            if ClassType.objects.exists():
                return
            types = {
                name: ClassType.objects.create(gym=gym, name=name, minutes=minutes, description=description)
                for name, minutes, description in CLASS_TYPES
            }
            people = {m.user.username: m for m in GymMembership.objects.select_related("user")}
            tz = ZoneInfo(gym.timezone)
            now = timezone.now()
            for kind, name, username, weekdays, start, minutes in WEEK:
                class_type = types[name] if kind == ItemKind.CLASS else None
                slot = schedule.Slot(kind, people[username], minutes, class_type, "" if class_type else name)
                for weekday in weekdays:
                    day = now.astimezone(tz).date() + timedelta(days=(weekday - now.astimezone(tz).weekday()) % 7)
                    starts_at = datetime.combine(day, start, tzinfo=tz)
                    if starts_at <= now:
                        starts_at += timedelta(weeks=1)
                    schedule.add(gym, slot, starts_at=starts_at, weekly=True)
        self.stdout.write(f"schedule         ironworks  {len(CLASS_TYPES)} class types, weekly classes and shifts")

    def _seed_inventory(self, gym: Gym) -> None:
        """Equipment with one machine being fixed, and stock with two items to reorder."""
        with tenant_context.use_gym(gym):
            if Equipment.objects.exists():
                return
            area = EquipmentArea
            for name, where, serial in [
                ("Treadmill 03", area.CARDIO, "TM-2291-03"),
                ("Spin bike 02", area.CARDIO, "SB-7710-02"),
                ("Squat rack 1", area.STRENGTH, "SR-1180-01"),
                ("Cable crossover", area.STRENGTH, "CC-0417"),
                ("Dumbbell set 2.5 - 40 kg", area.FREE_WEIGHTS, "DB-SET-A"),
            ]:
                inventory.add_equipment(gym, by=None, name=name, area=where, serial=serial)
            inventory.report_fault(Equipment.objects.get(name="Treadmill 03"), by=None, problem="Belt slipping")
            for name, unit, on_hand, reorder in [
                ("Gym towels", "pieces", 14, 30),
                ("Disinfectant spray", "bottles", 9, 6),
                ("Paper towel rolls", "rolls", 4, 10),
                ("Chalk blocks", "blocks", 18, 8),
            ]:
                inventory.add_stock_item(gym, by=None, name=name, unit=unit, on_hand=on_hand, reorder_level=reorder)
        self.stdout.write("inventory        ironworks  5 equipment (1 being fixed), 4 stock items (2 to reorder)")

    def _seed_events(self, gym: Gym) -> None:
        """This month's challenge, a paid hike with people going, a draft and a past event."""
        with tenant_context.use_gym(gym):
            if Event.objects.exists():
                return
            tz = ZoneInfo(gym.timezone)
            today = timezone.now().astimezone(tz).date()
            first = today.replace(day=1)
            last = (first + timedelta(days=32)).replace(day=1) - timedelta(days=1)
            soon = today + timedelta(days=3)
            saturday = soon + timedelta(days=(5 - soon.weekday()) % 7)  # at least 3 days away

            def at(day: date, hour: int) -> datetime:
                return datetime.combine(day, time(hour), tzinfo=tz)

            published = EventState.PUBLISHED
            challenge = Event.objects.create(
                gym=gym,
                title=f"{first:%B} challenge",
                description="100 sessions as a gym in one month. Every class and floor session counts.",
                starts_at=at(first, 5),
                ends_at=at(last, 22),
                registration_closes_at=at(last, 22),
                is_featured=True,
                state=published,
            )
            hike = Event.objects.create(
                gym=gym,
                title="Ngong Hills hike",
                description="The bus leaves the gym at 06:30 and is back by 14:00. Bring water and a snack.",
                location="Ngong Hills gate",
                starts_at=at(saturday, 7),
                ends_at=at(saturday, 13),
                capacity=30,
                price_kes=1500,
                state=published,
            )
            Event.objects.create(
                gym=gym,
                title="New Year bootcamp",
                description="Three mornings of coached sessions to start the year.",
                starts_at=at(last + timedelta(days=5), 6),
                ends_at=at(last + timedelta(days=7), 8),
                capacity=20,
                price_kes=2000,
            )
            Event.objects.create(
                gym=gym,
                title="Mobility workshop",
                location="Studio",
                starts_at=at(today - timedelta(weeks=3), 10),
                ends_at=at(today - timedelta(weeks=3), 12),
                state=published,
            )
            # Written directly, like the history: demo members are never sent receipts.
            admin = User.objects.get(username="ironworks-admin")
            demo = GymMembership.objects.filter(user__username__startswith="demo-").select_related("user")
            active = [m for m in demo.order_by("user__username") if has_access(gym=gym, on=today, user=m.user)]
            for member in active[:6]:
                EventRegistration.objects.create(
                    gym=gym, event=challenge, member=member, price_kes=0, state=RegistrationState.GOING
                )
                spot = EventRegistration.objects.create(
                    gym=gym, event=hike, member=member, price_kes=1500, state=RegistrationState.GOING
                )
                Payment.objects.create(
                    gym=gym,
                    purpose=PaymentPurpose.EVENT,
                    registration=spot,
                    period_count=1,
                    price_kes=1500,
                    amount_kes=1500,
                    method=PaymentMethod.CASH,
                    state=PaymentState.PAID,
                    recorded_by=admin,
                    paid_at=timezone.now(),
                )
            going = min(len(active), 6)
        self.stdout.write(f"events           ironworks  challenge, hike ({going} going), draft, past")

    def _seed_history(self, gym: Gym) -> None:
        """A year of demo members paying monthly, so the dashboard has something to show.

        They have no logins and are never texted. Same data on every run (fixed seed).
        """
        if User.objects.filter(username__startswith="demo-").exists():
            return
        rng = random.Random(7)  # noqa: S311 - demo data, not security
        tz = ZoneInfo(gym.timezone)
        today = subscriptions.gym_today(gym)
        admin = User.objects.get(username="ironworks-admin")
        with tenant_context.use_gym(gym):
            plans = {p.category: p for p in Plan.objects.filter(duration_unit="month")}
            demo: list[tuple[date, date, GymMembership, Subscription]] = []  # joined, paid until
            for n in range(48):
                # More people join recently: the gym is growing.
                months_ago = min(12, int(rng.triangular(0, 13, 1)))
                start = subscriptions.add_months(today, -months_ago) - timedelta(days=rng.randrange(0, 28))
                category = rng.choices(
                    [PlanCategory.STANDARD, PlanCategory.STUDENT, PlanCategory.FAMILY], weights=[6, 3, 1]
                )[0]
                plan = plans[category]
                user = User.objects.create(
                    username=f"demo-{n:02d}",
                    first_name=rng.choice(DEMO_FIRST_NAMES),
                    last_name=rng.choice(DEMO_LAST_NAMES),
                    phone_number=f"+25470010{n:04d}",
                )
                member = GymMembership.objects.create(user=user, role=Role.CLIENT)
                member.activate(reason="seed_dev history")
                member.save()
                sub = Subscription.objects.create(gym=gym, holder=user, plan=plan)
                dependants = [
                    Dependant.objects.create(gym=gym, subscription=sub, first_name=name, last_name=user.last_name)
                    for name in (["Baraka", "Imani"] if category == PlanCategory.FAMILY else [])
                ]
                stays_for = rng.choice([1, 2, 3, 6, 99, 99, 99])  # months before they stop renewing
                period_start, paid = start, 0
                while period_start <= today and paid < stays_for:
                    ends_on = subscriptions.add_months(period_start, 1) - timedelta(days=1)
                    mpesa = rng.random() < 0.8
                    payment = Payment.objects.create(
                        gym=gym,
                        subscription=sub,
                        plan=plan,
                        period_count=1,
                        price_kes=plan.price_kes,
                        amount_kes=plan.price_kes,
                        method=PaymentMethod.MPESA_CODE if mpesa else PaymentMethod.CASH,
                        mpesa_receipt="".join(rng.choices(string.ascii_uppercase + string.digits, k=10))
                        if mpesa
                        else "",
                        state=PaymentState.PAID,
                        recorded_by=admin,
                        paid_at=datetime.combine(period_start, time(10, rng.randrange(60)), tzinfo=tz),
                    )
                    period = SubscriptionPeriod.objects.create(
                        gym=gym,
                        subscription=sub,
                        payment=payment,
                        starts_on=period_start,
                        ends_on=ends_on,
                        plan=plan,
                        plan_snapshot=plan.snapshot(),
                        price_kes=plan.price_kes,
                    )
                    Seat.objects.create(gym=gym, period=period, user=user)
                    for dependant in dependants:
                        Seat.objects.create(gym=gym, period=period, dependant=dependant)
                    period_start, paid = ends_on + timedelta(days=1), paid + 1
                last_day = period_start - timedelta(days=1)
                Subscription.objects.filter(pk=sub.pk).update(
                    ends_on=last_day,
                    state=SubscriptionState.ACTIVE if last_day >= today else SubscriptionState.EXPIRED,
                )
                demo.append((start, last_day, member, sub))
            # The newest member came for a visit first, for the Visits conversion figure.
            _, _, newest, _ = max(demo, key=lambda row: row[0])
            visited = datetime.combine(today - timedelta(days=9), time(18, 0), tzinfo=tz)
            VisitRequest.objects.create(
                gym=gym,
                name=newest.user.get_full_name(),
                phone_number=newest.user.phone_number,
                preferred_day=visited.date(),
                part_of_day="evening",
                state=VisitState.JOINED,
                visit_at=visited,
                membership=newest,
            )
            # An M-Pesa prompt nobody answered, for "Needs attention": from the member whose
            # membership lapsed longest ago.
            _, _, _, lapsed = min(demo, key=lambda row: row[1])
            stuck = Payment.objects.create(
                gym=gym,
                subscription=lapsed,
                plan=lapsed.plan,
                period_count=1,
                price_kes=lapsed.plan.price_kes,
                amount_kes=lapsed.plan.price_kes,
                method=PaymentMethod.MPESA_PROMPT,
                phone_number=lapsed.holder.phone_number,
                state=PaymentState.PENDING,
                recorded_by=admin,
            )
            Payment.objects.filter(pk=stuck.pk).update(created_at=timezone.now() - timedelta(minutes=10))
        self.stdout.write("history          ironworks  48 demo members, a year of payments")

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
