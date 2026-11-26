import factory
from factory.django import DjangoModelFactory

from apps.accounts.models import User
from apps.tenancy.models import Gym, GymMembership, Role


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


# One factory per tenant-scoped model exposed by the API. The isolation suite
# fails if a TenantViewSet's model is missing here, so new endpoints cannot
# skip the cross-tenant tests.
TENANT_FACTORIES = {
    GymMembership: GymMembershipFactory,
}
