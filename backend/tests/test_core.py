"""Building blocks in apps.core: errors, permissions, tenancy guards, encryption, FSM helpers."""

from __future__ import annotations

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from rest_framework import exceptions
from rest_framework.test import APIRequestFactory

from apps.core import encryption, tenant_context
from apps.core.api.errors import problem_details_handler
from apps.core.api.permissions import HasGymRole, IsGymMember, gym_role
from apps.core.fsm import fsm_field, requires_role
from apps.core.models import StateTransition
from apps.core.observability import scrub_event
from apps.subscriptions.api import PlanSerializer
from apps.subscriptions.models import Plan
from apps.tenancy.models import Gym, GymMembership, Role

from .factories import GymMembershipFactory, PlanFactory, UserFactory

pytestmark = pytest.mark.django_db


def request_for(user=None, gym=None, method="get"):
    request = getattr(APIRequestFactory(), method)("/api/v1/thing/")
    request.user = user
    request.gym = gym
    return request


# --- Problem details -------------------------------------------------------------------


def test_django_permission_denied_becomes_a_403_problem():
    response = problem_details_handler(DjangoPermissionDenied(), {"request": None})

    assert response.status_code == 403
    assert response.data["type"].endswith("/forbidden")
    assert response.data["instance"] is None


def test_other_api_errors_get_the_generic_type():
    response = problem_details_handler(exceptions.APIException("Something odd"), {})

    assert response.data["type"].endswith("/error")
    assert response.data["detail"] == "Something odd"


def test_unexpected_errors_are_left_to_django():
    assert problem_details_handler(ValueError("bug"), {}) is None


# --- Permissions -----------------------------------------------------------------------


class View:
    read_roles = frozenset({Role.ADMIN})
    write_roles = frozenset({Role.ADMIN})


def test_platform_admins_pass_gym_checks_without_a_membership(gym_a):
    operator = UserFactory()
    operator.is_platform_admin = True
    request = request_for(operator, gym_a)

    assert IsGymMember().has_permission(request, View())
    assert HasGymRole().has_permission(request, View())


def test_no_role_without_a_gym_or_a_signed_in_user(gym_a):
    from django.contrib.auth.models import AnonymousUser

    assert gym_role(request_for(AnonymousUser(), gym_a)) is None
    assert gym_role(request_for(UserFactory(), None)) is None


def test_requires_role_checks_the_signed_in_users_role(gym_a):
    from django.contrib.auth.models import AnonymousUser

    check = requires_role(Role.ADMIN)
    plan = PlanFactory(gym=gym_a)
    operator = UserFactory()
    operator.is_platform_admin = True

    assert check.__name__ == "requires_role(admin)"
    assert check(plan, operator)
    assert not check(plan, AnonymousUser())
    assert check(plan, GymMembershipFactory(gym=gym_a, role=Role.ADMIN).user)
    assert not check(plan, GymMembershipFactory(gym=gym_a, role=Role.CLIENT).user)


def test_fsm_field_refuses_plain_fields():
    assert fsm_field(Plan).name == "state"
    with pytest.raises(TypeError, match=r"Plan\.name is not an FSM field"):
        fsm_field(Plan, "name")


# --- Tenant guards ---------------------------------------------------------------------


def test_serializers_refuse_another_gyms_objects(gym_a, gym_b):
    other_gyms_plan = PlanFactory(gym=gym_b)
    data = {"name": "Student", "duration_count": 1, "price_kes": 2500, "graduates_to": other_gyms_plan.pk}

    with tenant_context.use_gym(gym_a):
        serializer = PlanSerializer(data=data, context={"request": request_for(gym=gym_a)})
        assert not serializer.is_valid()
    assert serializer.errors["graduates_to"] == ["Not found."]

    without_gym = PlanSerializer(data=data, context={})
    assert without_gym.is_valid(), without_gym.errors


def test_saving_gym_data_needs_a_gym():
    with pytest.raises(tenant_context.TenantContextMissing, match="Cannot save Plan without a gym"):
        Plan(name="Standard", price_kes=3500).save()


def test_for_gym_filters_platform_wide_queries(gym_a, gym_b):
    mine = PlanFactory(gym=gym_a)
    PlanFactory(gym=gym_b)

    assert list(Plan.all_tenants.for_gym(gym_a)) == [mine]


def test_tenant_context_names_itself():
    assert repr(tenant_context.ALL_TENANTS) == "ALL_TENANTS"


def test_transitions_are_logged_readably(gym_a):
    member = GymMembershipFactory(gym=gym_a)
    member.deactivate(by=None, reason="left")
    member.save()

    log = StateTransition.objects.get(object_id=str(member.pk), transition="deactivate")
    assert str(log) == f"gymmembership:{member.pk} active→deactivated (deactivate)"


# --- Encryption ------------------------------------------------------------------------


@pytest.fixture
def fresh_keys():
    encryption._fernet.cache_clear()
    yield
    encryption._fernet.cache_clear()


def test_encryption_needs_keys(settings, fresh_keys):
    settings.FIELD_ENCRYPTION_KEYS = []
    with pytest.raises(ImproperlyConfigured, match="Set FIELD_ENCRYPTION_KEYS"):
        encryption.encrypt("secret")


def test_values_from_a_lost_key_cannot_be_read(settings, fresh_keys):
    from cryptography.fernet import Fernet

    settings.FIELD_ENCRYPTION_KEYS = [Fernet.generate_key().decode()]
    token = encryption.encrypt("secret")
    encryption._fernet.cache_clear()
    settings.FIELD_ENCRYPTION_KEYS = [Fernet.generate_key().decode()]

    with pytest.raises(ImproperlyConfigured, match="can't be read"):
        encryption.decrypt(token)


def test_empty_encrypted_values_are_stored_as_they_are(gym_a):
    from apps.payments.models import MpesaAccount

    from .factories import MpesaAccountFactory

    account = MpesaAccountFactory(gym=gym_a, passkey="")
    assert MpesaAccount.all_tenants.get(pk=account.pk).passkey == ""


# --- Sentry scrubbing ------------------------------------------------------------------


def test_sentry_events_lose_phones_and_secrets():
    event = {
        "request": {"headers": {"Authorization": "Bearer abc"}, "data": {"phone_number": "+254712345678"}},
        "message": "Prompt to 0712345678 failed",
        "extra": [{"passkey": "x"}, 3],
    }

    assert scrub_event(event, None) == {
        "request": {"headers": {"Authorization": "[scrubbed]"}, "data": {"phone_number": "[scrubbed]"}},
        "message": "Prompt to [phone] failed",
        "extra": [{"passkey": "[scrubbed]"}, 3],
    }


def test_gym_names_itself(gym_a):
    assert str(gym_a) == "Ironworks"
    assert isinstance(gym_a, Gym)
    assert GymMembership.all_tenants.count() == 0
