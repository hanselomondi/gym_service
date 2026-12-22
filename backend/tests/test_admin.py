"""The Django admin, for platform operators: every page renders, and read-only stays read-only."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.contrib import admin
from django.contrib.auth.models import Group
from django.urls import reverse

from apps.core import tenant_context
from apps.core.models import StateTransition
from apps.inventory import services as inventory
from apps.messaging.models import Channel, OutboundMessage, PushSubscription
from apps.notifications.models import Notification
from apps.payments.models import MpesaAccount
from apps.scheduling import services
from apps.scheduling.models import ItemKind
from apps.subscriptions.models import SubscriptionPeriod
from apps.tenancy.models import GymMembership, Invitation, Role

from .factories import (
    CampaignFactory,
    DependantFactory,
    EligibilityFactory,
    EventRegistrationFactory,
    GymMembershipFactory,
    MpesaAccountFactory,
    PaymentFactory,
    ScheduleItemFactory,
    StockItemFactory,
    VisitRequestFactory,
)

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _plain_static_files(settings):
    """Pages link to admin CSS; tests don't run collectstatic, so skip the hashed manifest."""
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }


@pytest.fixture
def rows(gym_a, admin_a):
    """One row of every model the admin shows."""
    membership = GymMembership.all_tenants.get(user=admin_a)
    membership.deactivate(by=None, reason="for the audit log")
    membership.save()
    payment = PaymentFactory(gym=gym_a)
    DependantFactory(gym=gym_a, subscription=payment.subscription)
    SubscriptionPeriod.all_tenants.create(
        gym=gym_a,
        subscription=payment.subscription,
        payment=payment,
        starts_on="2026-01-01",
        ends_on="2026-01-31",
        plan=payment.plan,
        plan_snapshot={},
        price_kes=payment.price_kes,
    )
    EligibilityFactory(gym=gym_a)
    MpesaAccountFactory(gym=gym_a)
    VisitRequestFactory(gym=gym_a)
    with tenant_context.use_gym(gym_a):
        weekly = ScheduleItemFactory(gym=gym_a)
        services.add(
            gym_a,
            services.Slot(ItemKind.CLASS, weekly.person, 60, weekly.class_type),
            starts_at=weekly.starts_at + timedelta(hours=2),
            weekly=True,
        )
    EventRegistrationFactory(gym=gym_a)
    campaign = CampaignFactory(gym=gym_a)
    Notification.all_tenants.create(gym=gym_a, user=admin_a, kind="campaign", title="Hi", body="Hi", campaign=campaign)
    PushSubscription.all_tenants.create(
        gym=gym_a, user=admin_a, endpoint="https://push.example/1", p256dh="key", auth="auth"
    )
    with tenant_context.use_gym(gym_a):
        treadmill = inventory.add_equipment(
            gym_a, by=None, name="Treadmill", purchase_price_kes=90_000, paid_with="mpesa"
        )
        inventory.report_fault(treadmill, by=None, problem="Belt slipping")
        inventory.receive(StockItemFactory(gym=gym_a), by=None, quantity=5)
    Group.objects.create(name="Operators")
    OutboundMessage.all_tenants.create(gym=gym_a, channel=Channel.SMS, recipient="+254700000000", body="Hi")
    Invitation.all_tenants.create(
        gym=gym_a,
        membership=GymMembershipFactory(gym=gym_a, role=Role.CLIENT),
        channel=Channel.SMS,
        recipient="+254700000000",
        token_hash="x" * 64,
        expires_at="2030-01-01T00:00:00Z",
    )


def test_every_admin_page_renders(admin_client, rows):
    for model, model_admin in admin.site._registry.items():
        meta = model._meta
        changelist = reverse(f"admin:{meta.app_label}_{meta.model_name}_changelist")
        assert admin_client.get(changelist).status_code == 200, changelist

        obj = model._default_manager.first()  # unscoped: all_tenants on gym-owned models
        assert obj is not None, f"no {meta.model_name} row to open"
        change = reverse(f"admin:{meta.app_label}_{meta.model_name}_change", args=[obj.pk])
        assert admin_client.get(change).status_code == 200, change
        assert str(obj)

        add = admin_client.get(reverse(f"admin:{meta.app_label}_{meta.model_name}_add"))
        can_add = model_admin.has_add_permission(add.wsgi_request)
        assert add.status_code == (200 if can_add else 403), meta.model_name


@pytest.mark.parametrize("model", [StateTransition, OutboundMessage, Invitation, PushSubscription])
def test_audit_and_message_rows_are_read_only(rf, model):
    model_admin = admin.site._registry[model]
    request = rf.get("/")
    assert not model_admin.has_add_permission(request)
    assert not model_admin.has_change_permission(request)
    if model is StateTransition:
        assert not model_admin.has_delete_permission(request)


def test_mpesa_keys_are_write_only_and_kept_when_left_empty(admin_client, gym_a):
    url = reverse("admin:payments_mpesaaccount_add")
    form = {"gym": gym_a.pk, "shortcode_type": "paybill", "shortcode": "174379", "environment": "sandbox"}

    missing = admin_client.post(url, {**form, "is_enabled": "on"})
    assert missing.status_code == 200
    assert missing.context["adminform"].form.errors.keys() == {"consumer_key", "consumer_secret", "passkey"}

    keys = {"consumer_key": "key-1", "consumer_secret": "secret-1", "passkey": "pass-1"}
    assert admin_client.post(url, {**form, **keys}).status_code == 302
    account = MpesaAccount.all_tenants.get()
    assert (account.consumer_key, account.consumer_secret, account.passkey) == ("key-1", "secret-1", "pass-1")

    change = reverse("admin:payments_mpesaaccount_change", args=[account.pk])
    page = admin_client.get(change).content.decode()
    assert "key-1" not in page and "secret-1" not in page

    assert admin_client.post(change, {**form, "consumer_key": "key-2"}).status_code == 302
    account.refresh_from_db()
    assert (account.consumer_key, account.consumer_secret) == ("key-2", "secret-1")


def test_gym_membership_gym_is_fixed_once_created(rf, gym_a):
    model_admin = admin.site._registry[GymMembership]
    member = GymMembershipFactory(gym=gym_a)
    assert model_admin.get_readonly_fields(rf.get("/"), member) == ("gym", "state")
    assert model_admin.get_readonly_fields(rf.get("/")) == ("state",)


def test_mpesa_form_saves_on_its_own(gym_a):
    from apps.payments.admin import MpesaAccountForm

    form = MpesaAccountForm(
        data={
            "gym": gym_a.pk,
            "shortcode_type": "till",
            "shortcode": "600000",
            "till_number": "123456",
            "environment": "sandbox",
            "consumer_key": "k",
            "consumer_secret": "s",
            "passkey": "p",
        }
    )
    assert form.is_valid(), form.errors
    account = form.save()
    assert MpesaAccount.all_tenants.get(pk=account.pk).consumer_secret == "s"
