"""Onboarding: an admin adds people; new people activate through a set-password link."""

import re
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.identity import FakeIdentityProvider
from apps.accounts.models import User
from apps.core import tenant_context
from apps.messaging.models import OutboundMessage
from apps.tenancy.models import GymMembership, Invitation, Role

from .factories import GymMembershipFactory, UserFactory

NEW_MEMBER = {
    "first_name": "Wanjiru",
    "last_name": "Njoroge",
    "phone_number": "0712 345 678",
    "role": "client",
    "channel": "sms",
}


@pytest.fixture
def client(db):
    """Someone with no account, e.g. opening their set-password link."""
    return APIClient()


@pytest.fixture
def onboard(gym_a, admin_a, client_for, django_capture_on_commit_callbacks):
    """POST /memberships/ as gym A's admin, running the after-commit sends."""

    def post(body=None, **overrides):
        with django_capture_on_commit_callbacks(execute=True):
            return client_for(admin_a, gym_a).post("/api/v1/memberships/", {**NEW_MEMBER, **(body or {}), **overrides})

    return post


def messages_to(recipient):
    return list(OutboundMessage.all_tenants.filter(recipient=recipient).order_by("created_at"))


def link_token(message):
    return re.search(r"/activate/([\w-]+)", message.body).group(1)


# --- Adding a new person --------------------------------------------------------------


def test_new_person_gets_a_login_and_an_sms_link(onboard, gym_a):
    res = onboard()

    assert res.status_code == 201, res.json()
    body = res.json()
    assert body["state"] == "invited"
    assert body["role"] == "client"
    assert body["user"]["phone_number"] == "+254712345678"
    assert body["user"]["username"] == "254712345678"
    assert body["invitation"]["channel"] == "sms"
    assert body["invitation"]["state"] == "pending"

    user = User.objects.get(username="254712345678")
    assert FakeIdentityProvider.users[user.idp_subject]["password"] is None

    [sms] = messages_to("+254712345678")
    assert sms.channel == "sms" and sms.state == "sent" and sms.kind == "service"
    assert "http://app.test/activate/" in sms.body
    assert "254712345678" in sms.body  # tells them what to sign in with


def test_email_link_and_email_as_username(onboard, mailoutbox):
    res = onboard(phone_number="", email="Wanjiru@Example.com", channel="email")

    assert res.status_code == 201, res.json()
    assert res.json()["user"]["username"] == "wanjiru@example.com"
    [mail] = mailoutbox
    assert mail.to == ["wanjiru@example.com"]
    assert "/activate/" in mail.body


def test_only_the_tokens_hash_is_stored(onboard):
    onboard()
    [sms] = messages_to("+254712345678")
    token = link_token(sms)
    invitation = Invitation.all_tenants.get()
    assert token not in invitation.token_hash
    assert len(invitation.token_hash) == 64


@pytest.mark.parametrize(
    ("override", "field"),
    [
        ({"phone_number": "", "email": ""}, "phone_number"),
        ({"phone_number": "12345"}, "phone_number"),
        ({"channel": "email"}, "channel"),  # no email to send to
        ({"phone_number": "", "email": "a@example.com", "channel": "sms"}, "channel"),
        ({"role": "owner"}, "role"),
    ],
)
def test_invalid_input_names_the_field(onboard, override, field):
    res = onboard(**override)
    assert res.status_code == 400
    assert field in res.json()["errors"]
    assert not GymMembership.all_tenants.filter(role=Role.CLIENT).exists()


# --- People who already have an account ------------------------------------------------


def test_existing_account_is_added_straight_away_and_notified(onboard, gym_a, gym_b):
    other_gym_member = GymMembershipFactory(gym=gym_b, user=UserFactory(phone_number="+254712345678")).user

    res = onboard()

    assert res.status_code == 201, res.json()
    assert res.json()["state"] == "active"
    assert res.json()["user"]["id"] == str(other_gym_member.pk)
    assert res.json()["invitation"] is None
    [sms] = messages_to("+254712345678")
    assert "added as a member" in sms.body
    assert f"http://{gym_a.slug}.app.test/enter" in sms.body
    assert "/activate/" not in sms.body


def test_existing_account_matched_by_email_gets_the_typed_phone(onboard, gym_b):
    user = GymMembershipFactory(gym=gym_b, user=UserFactory(email="w@example.com", phone_number="")).user

    res = onboard(email="w@example.com")

    assert res.status_code == 201
    user.refresh_from_db()
    assert user.phone_number == "+254712345678"


def test_someone_only_ever_invited_gets_a_link_not_a_notice(onboard, gym_b):
    GymMembershipFactory(gym=gym_b, user=UserFactory(phone_number="+254712345678"), state=GymMembership.State.INVITED)

    res = onboard()

    assert res.json()["state"] == "invited"
    assert "/activate/" in messages_to("+254712345678")[0].body


def test_already_in_this_gym_is_a_conflict(onboard, gym_a):
    GymMembershipFactory(gym=gym_a, user=UserFactory(phone_number="+254712345678"))

    res = onboard()

    assert res.status_code == 409
    assert res.json()["type"].endswith("/already-a-member")


def test_phone_and_email_of_different_people_is_a_conflict(onboard):
    UserFactory(phone_number="+254712345678")
    UserFactory(email="someone@example.com")

    res = onboard(email="someone@example.com")

    assert res.status_code == 409
    assert res.json()["type"].endswith("/contact-conflict")


# --- Who may onboard -------------------------------------------------------------------


@pytest.mark.parametrize("role", [Role.CLIENT, Role.INSTRUCTOR, Role.STAFF])
def test_only_admins_can_onboard(gym_a, client_for, role):
    user = GymMembershipFactory(gym=gym_a, role=role).user
    res = client_for(user, gym_a).post("/api/v1/memberships/", NEW_MEMBER)
    assert res.status_code == 403


def test_admin_of_another_gym_cannot_onboard_here(gym_b, admin_a, client_for):
    res = client_for(admin_a, gym_b).post("/api/v1/memberships/", NEW_MEMBER)
    assert res.status_code == 404


# --- Activation ------------------------------------------------------------------------


def test_setting_a_password_activates_the_membership(onboard, client):
    onboard()
    token = link_token(messages_to("+254712345678")[0])

    page = client.get(f"/api/v1/public/invitations/{token}/")
    assert page.status_code == 200
    assert page.json()["state"] == "valid"
    assert page.json()["gym_name"] == "Ironworks"
    assert page.json()["username"] == "254712345678"

    res = client.post(f"/api/v1/public/invitations/{token}/accept/", {"password": "a-good-password"})
    assert res.status_code == 204

    user = User.objects.get(username="254712345678")
    assert FakeIdentityProvider.users[user.idp_subject]["password"] == "a-good-password"
    with tenant_context.all_tenants():
        assert GymMembership.objects.get(user=user).state == "active"
        assert Invitation.objects.get().state == "accepted"
    assert client.get(f"/api/v1/public/invitations/{token}/").json()["state"] == "used"


def test_a_link_works_only_once(onboard, client):
    onboard()
    token = link_token(messages_to("+254712345678")[0])
    client.post(f"/api/v1/public/invitations/{token}/accept/", {"password": "a-good-password"})

    res = client.post(f"/api/v1/public/invitations/{token}/accept/", {"password": "another-password"})

    assert res.status_code == 410
    assert res.json()["type"].endswith("/invitation-used")


def test_an_expired_link_is_refused(onboard, client):
    onboard()
    token = link_token(messages_to("+254712345678")[0])
    Invitation.all_tenants.update(expires_at=timezone.now() - timedelta(minutes=1))

    assert client.get(f"/api/v1/public/invitations/{token}/").json()["state"] == "expired"
    res = client.post(f"/api/v1/public/invitations/{token}/accept/", {"password": "a-good-password"})
    assert res.status_code == 410
    assert res.json()["type"].endswith("/invitation-expired")


def test_a_weak_password_is_refused_and_the_link_still_works(onboard, client):
    onboard()
    token = link_token(messages_to("+254712345678")[0])

    res = client.post(f"/api/v1/public/invitations/{token}/accept/", {"password": "short"})

    assert res.status_code == 400
    assert res.json()["type"].endswith("/password-rejected")
    assert "minimum length 10" in res.json()["detail"]
    assert client.get(f"/api/v1/public/invitations/{token}/").json()["state"] == "valid"


def test_unknown_link_is_404(client, db):
    res = client.get("/api/v1/public/invitations/not-a-real-token/")
    assert res.status_code == 404
    assert res.json()["type"].endswith("/invitation-not-found")


def test_public_link_pages_ignore_stale_tokens(onboard, client):
    onboard()
    token = link_token(messages_to("+254712345678")[0])
    client.credentials(HTTP_AUTHORIZATION="Bearer not-a-valid-token")
    assert client.get(f"/api/v1/public/invitations/{token}/").status_code == 200


# --- Resending -------------------------------------------------------------------------


def test_resend_replaces_the_old_link(onboard, gym_a, admin_a, client_for, client, django_capture_on_commit_callbacks):
    membership_id = onboard().json()["id"]
    old_token = link_token(messages_to("+254712345678")[0])

    with django_capture_on_commit_callbacks(execute=True):
        res = client_for(admin_a, gym_a).post(f"/api/v1/memberships/{membership_id}/resend-invitation/", {})

    assert res.status_code == 200
    assert res.json()["invitation"]["state"] == "pending"
    new_token = link_token(messages_to("+254712345678")[1])
    assert new_token != old_token
    assert client.get(f"/api/v1/public/invitations/{old_token}/").json()["state"] == "used"
    assert client.get(f"/api/v1/public/invitations/{new_token}/").json()["state"] == "valid"


def test_resend_for_an_active_person_is_refused(gym_a, admin_a, client_for):
    active = GymMembershipFactory(gym=gym_a)
    res = client_for(admin_a, gym_a).post(f"/api/v1/memberships/{active.pk}/resend-invitation/", {})
    assert res.status_code == 409
    assert res.json()["type"].endswith("/not-invited")


def test_resend_for_another_gyms_person_is_404(gym_a, gym_b, admin_a, client_for):
    foreign = GymMembershipFactory(gym=gym_b, state=GymMembership.State.INVITED)
    res = client_for(admin_a, gym_a).post(f"/api/v1/memberships/{foreign.pk}/resend-invitation/", {})
    assert res.status_code == 404


# --- Failures ---------------------------------------------------------------------------


def test_keycloak_down_changes_nothing(onboard, monkeypatch):
    from apps.accounts.identity import IdentityProviderError

    def unreachable(self, login):
        raise IdentityProviderError("connection refused")

    monkeypatch.setattr(FakeIdentityProvider, "create_user", unreachable)

    res = onboard()

    assert res.status_code == 503
    assert res.json()["type"].endswith("/identity-provider-unavailable")
    assert not User.objects.filter(phone_number="+254712345678").exists()
    assert not OutboundMessage.all_tenants.exists()


def test_a_failed_sms_is_recorded_and_the_person_is_still_added(onboard, monkeypatch):
    from apps.messaging.backends import LogSmsBackend

    def broken(self, to, body):
        raise RuntimeError("provider down")

    monkeypatch.setattr(LogSmsBackend, "send", broken)

    res = onboard()

    assert res.status_code == 201
    [sms] = messages_to("+254712345678")
    assert sms.state == "failed"
    assert "provider down" in sms.error


# --- Edge cases ------------------------------------------------------------------------


def test_an_account_made_without_a_login_gets_one(onboard):
    user = UserFactory(phone_number="+254712345678", idp_subject=None)

    assert onboard().json()["state"] == "invited"

    user.refresh_from_db()
    assert user.idp_subject in FakeIdentityProvider.users


def test_existing_account_matched_by_phone_gets_the_typed_email(onboard, gym_b):
    user = GymMembershipFactory(gym=gym_b, user=UserFactory(phone_number="+254712345678", email="")).user

    assert onboard(email="Wanjiru@Example.com").status_code == 201

    user.refresh_from_db()
    assert user.email == "wanjiru@example.com"


def test_a_username_taken_by_someone_else_is_a_conflict(onboard):
    UserFactory(username="wanjiru@example.com", email="other@example.com", phone_number="")

    res = onboard(phone_number="", email="wanjiru@example.com", channel="email")

    assert res.status_code == 409
    assert res.json()["type"].endswith("/contact-conflict")
    assert "already taken" in res.json()["detail"]


def test_existing_account_is_told_by_email_when_asked(onboard, gym_b, mailoutbox):
    GymMembershipFactory(gym=gym_b, user=UserFactory(phone_number="+254712345678", email="w@example.com"))

    assert onboard(channel="email", email="w@example.com").json()["state"] == "active"

    [email] = mailoutbox
    assert email.subject == "You've been added to Ironworks"
    assert "Sign in with your existing account" in email.body


def test_no_message_without_somewhere_to_send_it(gym_a, gym_b, admin_a):
    from apps.tenancy.onboarding import NewPerson, NoContact, onboard_person

    GymMembershipFactory(gym=gym_b, user=UserFactory(phone_number="+254712345678", email=""))
    person = NewPerson(
        first_name="Wanjiru", last_name="Njoroge", role=Role.CLIENT, channel="email", phone_number="+254712345678"
    )

    with pytest.raises(NoContact, match="no email"):
        onboard_person(gym_a, admin_a, person)


def test_accepting_an_unknown_link_is_404(client, db):
    res = client.post("/api/v1/public/invitations/not-a-real-token/accept/", {"password": "a-good-password"})

    assert res.status_code == 404
    assert res.json()["type"].endswith("/invitation-not-found")


def test_keycloak_down_when_setting_a_password_keeps_the_link(onboard, client, monkeypatch):
    from apps.accounts.identity import IdentityProviderError

    onboard()
    token = link_token(messages_to("+254712345678")[0])

    def down(self, subject, password):
        raise IdentityProviderError("refused")

    monkeypatch.setattr(FakeIdentityProvider, "set_password", down)
    res = client.post(f"/api/v1/public/invitations/{token}/accept/", {"password": "a-good-password"})

    assert res.status_code == 503
    assert res.json()["type"].endswith("/identity-provider-unavailable")
    assert client.get(f"/api/v1/public/invitations/{token}/").json()["state"] == "valid"


# --- Joining after a visit request ------------------------------------------------------


def visit_of(visit):
    from apps.visits.models import VisitRequest

    return VisitRequest.all_tenants.get(pk=visit.pk)


def test_onboard_as_member_links_the_visit_request(onboard, gym_a):
    from apps.visits.models import VisitState

    from .factories import VisitRequestFactory

    visit = VisitRequestFactory(
        gym=gym_a, phone_number="+254799999999", state=VisitState.VISITED, visit_at=timezone.now()
    )

    res = onboard(visit_request=str(visit.pk))

    assert res.status_code == 201, res.content
    joined = visit_of(visit)
    assert joined.state == VisitState.JOINED
    assert str(joined.membership_id) == res.json()["id"]


def test_the_same_phone_within_60_days_links_it(onboard, gym_a):
    from apps.visits.models import VisitRequest, VisitState

    from .factories import VisitRequestFactory

    recent = VisitRequestFactory(
        gym=gym_a, phone_number="+254712345678", state=VisitState.VISITED, visit_at=timezone.now() - timedelta(days=50)
    )
    stale = VisitRequestFactory(gym=gym_a, phone_number="+254712345678", state=VisitState.EXPIRED)
    VisitRequest.all_tenants.filter(pk=stale.pk).update(created_at=timezone.now() - timedelta(days=61))
    other_gym = VisitRequestFactory(phone_number="+254712345678", state=VisitState.VISITED, visit_at=timezone.now())

    assert onboard().status_code == 201

    assert visit_of(recent).state == VisitState.JOINED
    assert visit_of(stale).state == VisitState.EXPIRED
    assert visit_of(other_gym).state == VisitState.VISITED


def test_staff_are_never_linked_to_a_visit(onboard, gym_a):
    from apps.visits.models import VisitState

    from .factories import VisitRequestFactory

    visit = VisitRequestFactory(gym=gym_a, phone_number="+254712345678")

    assert onboard(role="staff").status_code == 201

    assert visit_of(visit).state == VisitState.NEW


@pytest.mark.parametrize("state", ["declined", "joined"])
def test_a_closed_visit_cannot_be_linked_and_nobody_is_added(onboard, gym_a, state):
    from .factories import VisitRequestFactory

    member = GymMembershipFactory(gym=gym_a) if state == "joined" else None
    visit = VisitRequestFactory(gym=gym_a, state=state, membership=member)

    res = onboard(visit_request=str(visit.pk))

    assert res.status_code == 409
    assert res.json()["type"].endswith("/visit-not-joinable")
    assert not User.objects.filter(phone_number="+254712345678").exists()


def test_another_gyms_visit_cannot_be_linked(onboard, gym_b):
    from .factories import VisitRequestFactory

    visit = VisitRequestFactory(gym=gym_b)

    assert onboard(visit_request=str(visit.pk)).status_code == 409
