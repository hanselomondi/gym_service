import datetime

import factory
from factory.django import DjangoModelFactory

from apps.accounts.models import User
from apps.events.models import Event, EventRegistration, EventState, RegistrationState
from apps.inventory.models import Equipment, EquipmentArea, StockItem
from apps.notifications.models import Audience, Campaign
from apps.payments.models import MpesaAccount, Payment, PaymentMethod, PaymentState
from apps.scheduling.models import ClassType, ItemKind, ScheduleItem
from apps.subscriptions.models import Dependant, Eligibility, EligibilityRule, Plan, Subscription
from apps.tenancy.models import Gym, GymMembership, Role
from apps.visits.models import PartOfDay, VisitRequest


class TenantFactory(DjangoModelFactory):
    """Creates tenant-scoped rows through the unscoped manager, with an explicit gym."""

    class Meta:
        abstract = True

    @classmethod
    def _get_manager(cls, model_class):
        return model_class.all_tenants


class GymFactory(DjangoModelFactory):
    class Meta:
        model = Gym

    name = factory.Sequence(lambda n: f"Gym {n}")
    slug = factory.Sequence(lambda n: f"gym-{n}")


class UserFactory(DjangoModelFactory):
    class Meta:
        model = User

    username = factory.Sequence(lambda n: f"user{n}")
    email = factory.LazyAttribute(lambda o: f"{o.username}@example.com")
    idp_subject = factory.Faker("uuid4")


class GymMembershipFactory(TenantFactory):
    class Meta:
        model = GymMembership

    gym = factory.SubFactory(GymFactory)
    user = factory.SubFactory(UserFactory)
    role = Role.CLIENT

    @classmethod
    def _create(cls, model_class, *args, state=GymMembership.State.ACTIVE, **kwargs):
        obj = super()._create(model_class, *args, **kwargs)
        if state != GymMembership.State.INVITED:
            obj.activate()
            obj.save()
        if state == GymMembership.State.DEACTIVATED:
            obj.deactivate()
            obj.save()
        return obj


class PlanFactory(TenantFactory):
    class Meta:
        model = Plan

    gym = factory.SubFactory(GymFactory)
    name = factory.Sequence(lambda n: f"Plan {n}")
    duration_count = 1
    price_kes = 3500


class SubscriptionFactory(TenantFactory):
    class Meta:
        model = Subscription

    gym = factory.SubFactory(GymFactory)
    holder = factory.SubFactory(UserFactory)
    plan = factory.SubFactory(PlanFactory, gym=factory.SelfAttribute("..gym"))


class DependantFactory(TenantFactory):
    class Meta:
        model = Dependant

    gym = factory.SubFactory(GymFactory)
    subscription = factory.SubFactory(SubscriptionFactory, gym=factory.SelfAttribute("..gym"))
    first_name = "Baraka"
    last_name = factory.Sequence(lambda n: f"Kid{n}")


class EligibilityFactory(TenantFactory):
    class Meta:
        model = Eligibility

    gym = factory.SubFactory(GymFactory)
    user = factory.SubFactory(UserFactory)
    rule = EligibilityRule.STUDENT_ID
    id_type = "Student ID"
    id_last4 = "1234"
    valid_until = factory.LazyFunction(lambda: datetime.date.today() + datetime.timedelta(days=200))


# One factory per tenant-scoped model exposed by the API. The isolation suite
# fails if a TenantViewSet's model is missing here, so new endpoints cannot
# skip the cross-tenant tests.
class PaymentFactory(TenantFactory):
    """A paid cash payment row, without periods. Use `payments.services` for real flows."""

    class Meta:
        model = Payment

    gym = factory.SubFactory(GymFactory)
    subscription = factory.SubFactory(SubscriptionFactory, gym=factory.SelfAttribute("..gym"))
    plan = factory.SelfAttribute("subscription.plan")
    period_count = 1
    price_kes = factory.SelfAttribute("plan.price_kes")
    amount_kes = factory.LazyAttribute(lambda o: o.price_kes * o.period_count)
    method = PaymentMethod.CASH
    state = PaymentState.PAID
    paid_at = factory.Faker("date_time_this_month", tzinfo=datetime.UTC)


class MpesaAccountFactory(TenantFactory):
    class Meta:
        model = MpesaAccount

    gym = factory.SubFactory(GymFactory)
    shortcode = "174379"
    consumer_key = "test-key"
    consumer_secret = "test-secret"
    passkey = "test-passkey"


class VisitRequestFactory(TenantFactory):
    class Meta:
        model = VisitRequest

    gym = factory.SubFactory(GymFactory)
    name = factory.Faker("name")
    phone_number = factory.Sequence(lambda n: f"+2547{n:08d}")
    preferred_day = factory.LazyFunction(lambda: datetime.date.today() + datetime.timedelta(days=1))
    part_of_day = PartOfDay.MORNING


class ClassTypeFactory(TenantFactory):
    class Meta:
        model = ClassType

    name = factory.Sequence(lambda n: f"Class {n}")
    minutes = 60


class ScheduleItemFactory(TenantFactory):
    """A one-off class tomorrow at 06:00 UTC, taught by an instructor."""

    class Meta:
        model = ScheduleItem

    kind = ItemKind.CLASS
    class_type = factory.SubFactory(ClassTypeFactory, gym=factory.SelfAttribute("..gym"))
    person = factory.SubFactory(GymMembershipFactory, gym=factory.SelfAttribute("..gym"), role=Role.INSTRUCTOR)
    starts_at = factory.LazyFunction(
        lambda: datetime.datetime.combine(
            datetime.date.today() + datetime.timedelta(days=1), datetime.time(6), tzinfo=datetime.UTC
        )
    )
    ends_at = factory.LazyAttribute(lambda o: o.starts_at + datetime.timedelta(minutes=60))
    occurs_on = factory.LazyAttribute(lambda o: o.starts_at.date())


class EventFactory(TenantFactory):
    """A published, free hike next week, 07:00–13:00 UTC."""

    class Meta:
        model = Event

    gym = factory.SubFactory(GymFactory)
    title = factory.Sequence(lambda n: f"Hike {n}")
    location = "Ngong Hills gate"
    starts_at = factory.LazyFunction(
        lambda: datetime.datetime.combine(
            datetime.date.today() + datetime.timedelta(days=7), datetime.time(7), tzinfo=datetime.UTC
        )
    )
    ends_at = factory.LazyAttribute(lambda o: o.starts_at + datetime.timedelta(hours=6))
    state = EventState.PUBLISHED


class EventRegistrationFactory(TenantFactory):
    """A free spot someone holds."""

    class Meta:
        model = EventRegistration

    gym = factory.SubFactory(GymFactory)
    event = factory.SubFactory(EventFactory, gym=factory.SelfAttribute("..gym"))
    member = factory.SubFactory(GymMembershipFactory, gym=factory.SelfAttribute("..gym"))
    price_kes = factory.SelfAttribute("event.price_kes")
    state = RegistrationState.GOING


class CampaignFactory(TenantFactory):
    """A message to everyone, scheduled for tomorrow."""

    class Meta:
        model = Campaign

    gym = factory.SubFactory(GymFactory)
    title = "Closed on Jamhuri Day"
    body = "We're closed on Saturday 12 December. See you on Monday."
    audience = Audience.EVERYONE
    send_at = factory.LazyFunction(lambda: datetime.datetime.now(datetime.UTC) + datetime.timedelta(days=1))
    created_by = factory.SubFactory(UserFactory)


class EquipmentFactory(TenantFactory):
    class Meta:
        model = Equipment

    gym = factory.SubFactory(GymFactory)
    name = factory.Sequence(lambda n: f"Treadmill {n:02d}")
    area = EquipmentArea.CARDIO


class StockItemFactory(TenantFactory):
    class Meta:
        model = StockItem

    gym = factory.SubFactory(GymFactory)
    name = factory.Sequence(lambda n: f"Towels {n}")
    unit = "pieces"
    on_hand = 20
    reorder_level = 10


TENANT_FACTORIES = {
    GymMembership: GymMembershipFactory,
    Plan: PlanFactory,
    Subscription: SubscriptionFactory,
    Dependant: DependantFactory,
    Eligibility: EligibilityFactory,
    Payment: PaymentFactory,
    VisitRequest: VisitRequestFactory,
    ClassType: ClassTypeFactory,
    ScheduleItem: ScheduleItemFactory,
    Event: EventFactory,
    EventRegistration: EventRegistrationFactory,
    Campaign: CampaignFactory,
    Equipment: EquipmentFactory,
    StockItem: StockItemFactory,
}
