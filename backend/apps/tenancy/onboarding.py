"""Adding people to a gym, and the set-password links that activate them.

    onboard_person()     admin adds someone: new login + invitation, or an existing
                         account added straight away
    resend_invitation()  a fresh link for someone who hasn't set their password yet
    find_invitation()    what the public activation page shows for a link
    accept_invitation()  the person sets their password from the link

Keycloak is called before the database is changed, so a Keycloak failure changes
nothing. If the database write fails after Keycloak created a login, the next attempt
finds and reuses that login (see `IdentityProvider.create_user`).
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import status

from apps.accounts.identity import IdentityProviderError, NewLogin, PasswordRejected, get_identity_provider
from apps.accounts.models import User
from apps.accounts.phone import phone_username
from apps.core import tenant_context
from apps.core.api.errors import ProblemError
from apps.messaging.models import Channel
from apps.messaging.services import send_message

from .models import Gym, GymMembership, Invitation, Role

# --- Errors (RFC 9457 problem types) ---------------------------------------------------


class AlreadyAMember(ProblemError):
    status_code = status.HTTP_409_CONFLICT
    code = "already-a-member"
    title = "Already in this gym"
    default_detail = "This person is already in this gym."


class ContactConflict(ProblemError):
    status_code = status.HTTP_409_CONFLICT
    code = "contact-conflict"
    title = "Phone and email belong to different people"
    default_detail = "This phone number and this email belong to two different accounts. Use one of them."


class NoContact(ProblemError):
    status_code = status.HTTP_400_BAD_REQUEST
    code = "no-contact"
    title = "Nowhere to send the message"
    default_detail = "This person has no contact for the chosen channel. Add one or pick the other channel."


class NotInvited(ProblemError):
    status_code = status.HTTP_409_CONFLICT
    code = "not-invited"
    title = "Already activated"
    default_detail = "This person has already set their password, so there is no link to resend."


class InvitationNotFound(ProblemError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "invitation-not-found"
    title = "Link not found"
    default_detail = "This link isn't valid. Check you opened the whole link from your message."


class InvitationExpired(ProblemError):
    status_code = status.HTTP_410_GONE
    code = "invitation-expired"
    title = "Link expired"
    default_detail = "This link has expired. Ask your gym to send a new one."


class InvitationUsed(ProblemError):
    status_code = status.HTTP_410_GONE
    code = "invitation-used"
    title = "Link already used"
    default_detail = "This link has already been used or replaced by a newer one."


class PasswordNotAccepted(ProblemError):
    status_code = status.HTTP_400_BAD_REQUEST
    code = "password-rejected"
    title = "Choose a different password"
    default_detail = "This password doesn't meet the rules."


class IdentityUnavailable(ProblemError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "identity-provider-unavailable"
    title = "Sign-in service unavailable"
    default_detail = "We couldn't reach the sign-in service. Nothing was changed; try again in a minute."


# --- Onboarding -------------------------------------------------------------------------

ROLE_WORDS: dict[str, str] = {
    Role.CLIENT: "member",
    Role.INSTRUCTOR: "instructor",
    Role.STAFF: "staff member",
    Role.ADMIN: "admin",
}


@dataclass(frozen=True)
class NewPerson:
    first_name: str
    last_name: str
    role: str
    channel: str
    phone_number: str = ""  # E.164, already normalised
    email: str = ""


@transaction.atomic
def onboard_person(gym: Gym, by: User, person: NewPerson, *, from_visit: Any = None) -> GymMembership:
    """Add someone to `gym`. Returns their membership: `invited` with a link on its way,
    or `active` if they already had an account and were only notified.

    A new member who asked to visit first marks that visit request joined: `from_visit`
    (the request "Onboard as member" started from), or a recent one with their phone number.
    """
    from apps.visits import services as visits  # visits depends on tenancy, not the other way

    user = _find_existing_user(person)
    if user is not None:
        _fill_missing_contacts(user, person)
    with tenant_context.use_gym(gym):
        visit = visits.joinable_visit(from_visit) if from_visit else None
        if user is not None and GymMembership.objects.filter(user=user).exists():
            raise AlreadyAMember()
        membership = _add_to_gym(gym, by, person, user)
        if person.role == Role.CLIENT:
            visits.record_join(membership, phone_number=person.phone_number, visit=visit)
        return membership


def _add_to_gym(gym: Gym, by: User, person: NewPerson, user: User | None) -> GymMembership:
    if user is not None and _has_password(user):
        membership = GymMembership(user=user, role=person.role)
        membership.save()
        membership.activate(by=by, reason="Added by an admin; already had an account")
        membership.save()
        _notify_added(gym, membership, person.channel)
        return membership

    if user is None:
        user = _create_user(person)
    elif not user.idp_subject:
        user.idp_subject = _create_login(user)
        user.save(update_fields=["idp_subject"])
    membership = GymMembership(user=user, role=person.role)
    membership.save()
    _issue_invitation(gym, membership, by, person.channel)
    return membership


@transaction.atomic
def resend_invitation(membership: GymMembership, by: User, channel: str | None = None) -> Invitation:
    if membership.state != GymMembership.State.INVITED:
        raise NotInvited()
    last = membership.invitations.order_by("-created_at").first()
    return _issue_invitation(membership.gym, membership, by, channel or (last.channel if last else Channel.SMS))


def _find_existing_user(person: NewPerson) -> User | None:
    match = Q()
    if person.phone_number:
        match |= Q(phone_number=person.phone_number)
    if person.email:
        match |= Q(email__iexact=person.email)
    users = list(User.objects.filter(match)[:2]) if match else []
    if len(users) > 1:
        raise ContactConflict()
    return users[0] if users else None


def _fill_missing_contacts(user: User, person: NewPerson) -> None:
    """Keep a contact the admin typed if the account has none yet; never overwrite one."""
    changed = []
    if person.phone_number and not user.phone_number:
        user.phone_number = person.phone_number
        changed.append("phone_number")
    if person.email and not user.email:
        user.email = person.email.lower()
        changed.append("email")
    if changed:
        user.save(update_fields=changed)


def _has_password(user: User) -> bool:
    """Whether the person can already sign in: they activated a membership somewhere.

    Someone only ever invited (in any gym) hasn't set a password yet, so they get a link.
    """
    return GymMembership.all_tenants.filter(user=user).exclude(state=GymMembership.State.INVITED).exists()


def _create_user(person: NewPerson) -> User:
    username = person.email.lower() if person.email else phone_username(person.phone_number)
    if User.objects.filter(username=username).exists():
        raise ContactConflict(f"The username {username} is already taken by another account.")
    user = User(
        username=username,
        email=person.email.lower(),
        first_name=person.first_name,
        last_name=person.last_name,
        phone_number=person.phone_number,
    )
    user.idp_subject = _create_login(user)
    user.save()
    return user


def _create_login(user: User) -> str:
    try:
        return get_identity_provider().create_user(
            NewLogin(username=user.username, first_name=user.first_name, last_name=user.last_name, email=user.email)
        )
    except IdentityProviderError as exc:
        raise IdentityUnavailable() from exc


def _issue_invitation(gym: Gym, membership: GymMembership, by: User | None, channel: str) -> Invitation:
    user = membership.user
    recipient = _recipient(user, channel)
    with tenant_context.use_gym(gym):
        for pending in membership.invitations.filter(state=Invitation.State.PENDING):
            pending.revoke(by=by, reason="A new link was sent")
            pending.save()
        token = secrets.token_urlsafe(32)
        invitation = Invitation(
            membership=membership,
            channel=channel,
            recipient=recipient,
            token_hash=hash_token(token),
            expires_at=timezone.now() + timedelta(hours=settings.INVITATION_TTL_HOURS),
            sent_by=by,
        )
        invitation.save()

    link = f"{settings.APP_BASE_URL}/activate/{token}"
    hours = settings.INVITATION_TTL_HOURS
    if channel == Channel.SMS:
        body = (
            f"{gym.name}: Hi {user.first_name}, set your password within {hours} hours: {link} "
            f"Then sign in as {user.username}"
        )
        send_message(gym=gym, channel=channel, to=recipient, body=body)
    else:
        body = (
            f"Hi {user.first_name},\n\n"
            f"{gym.name} has set up your account. Set your password here within {hours} hours:\n\n"
            f"{link}\n\n"
            f"Then sign in with: {user.username}\n\n"
            f"If you weren't expecting this, you can ignore this email."
        )
        send_message(gym=gym, channel=channel, to=recipient, subject=f"Set your password for {gym.name}", body=body)
    return invitation


def _notify_added(gym: Gym, membership: GymMembership, channel: str) -> None:
    user = membership.user
    recipient = _recipient(user, channel)
    sign_in = gym.site_url("/enter")
    role = ROLE_WORDS.get(membership.role, membership.role)
    if channel == Channel.SMS:
        body = f"{gym.name}: Hi {user.first_name}, you've been added as a {role}. Sign in with your account: {sign_in}"
        send_message(gym=gym, channel=channel, to=recipient, body=body)
    else:
        body = (
            f"Hi {user.first_name},\n\n{gym.name} has added you as a {role}. "
            f"Sign in with your existing account:\n\n{sign_in}\n"
        )
        send_message(gym=gym, channel=channel, to=recipient, subject=f"You've been added to {gym.name}", body=body)


def _recipient(user: User, channel: str) -> str:
    recipient = user.phone_number if channel == Channel.SMS else user.email
    if not recipient:
        raise NoContact(f"This person has no {'phone number' if channel == Channel.SMS else 'email'} to send to.")
    return recipient


# --- Activation (public) ---------------------------------------------------------------


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def find_invitation(token: str) -> Invitation:
    """The invitation behind a link, whatever its state. Raises `InvitationNotFound`."""
    with tenant_context.all_tenants():
        invitation = (
            Invitation.objects.select_related("membership__user", "gym").filter(token_hash=hash_token(token)).first()
        )
    if invitation is None:
        raise InvitationNotFound()
    return invitation


def link_state(invitation: Invitation) -> str:
    """valid, expired or used, as the activation page shows it."""
    if invitation.state != Invitation.State.PENDING or invitation.membership.state != GymMembership.State.INVITED:
        return "used"
    return "expired" if invitation.is_expired else "valid"


@transaction.atomic
def accept_invitation(token: str, password: str) -> Invitation:
    with tenant_context.all_tenants():
        invitation = (
            Invitation.objects.select_for_update()
            .select_related("membership__user", "gym")
            .filter(token_hash=hash_token(token))
            .first()
        )
    if invitation is None:
        raise InvitationNotFound()
    state = link_state(invitation)
    if state == "used":
        raise InvitationUsed()
    if state == "expired":
        raise InvitationExpired()

    membership = invitation.membership
    user = membership.user
    try:
        get_identity_provider().set_password(user.idp_subject, password)
    except PasswordRejected as exc:
        raise PasswordNotAccepted(str(exc)) from exc
    except IdentityProviderError as exc:
        raise IdentityUnavailable() from exc

    with tenant_context.use_gym(invitation.gym):
        invitation.accept(by=user, reason="Password set from the link")
        invitation.save()
        membership.activate(by=user, reason="Password set from the invitation link")
        membership.save()
    return invitation
