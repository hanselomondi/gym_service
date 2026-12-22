"""Running events: who can register, paying for a spot, cancelling, and refunds.

Spots are counted with the event row locked, so two people can't take the last one. A spot
waiting for an M-Pesa prompt counts as taken until the payment fails or times out
(`payments.services` calls `payment_failed`).

Refunds: the app can't send money back. When the gym cancels a paid spot (one person, or
the whole event), the payment becomes `refund_due`; staff send the money and mark it
refunded. A member who cancels their own paid spot gets nothing back.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, cast
from uuid import UUID
from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils import timezone

from apps.core.api.errors import ProblemError
from apps.notifications.models import NotificationKind
from apps.notifications.services import notify
from apps.payments import services as payments
from apps.payments.models import Payment, PaymentState
from apps.payments.services import PROMPT_IN_PROGRESS, PaymentInProgress, ReasonRequired
from apps.subscriptions.services import gym_today, has_access
from apps.tenancy.models import GymMembership

from .models import LIVE_REGISTRATION_STATES, Event, EventRegistration, EventState, RegistrationState

# --- Errors ---------------------------------------------------------------------------------


class RegistrationClosed(ProblemError):
    status_code = 409
    code = "registration-closed"
    title = "Registration is closed"
    default_detail = "This event isn't taking registrations."


class EventFull(ProblemError):
    status_code = 409
    code = "event-full"
    title = "The event is full"
    default_detail = "Every spot is taken. One may open up if someone cancels."


class MembershipRequired(ProblemError):
    status_code = 409
    code = "membership-required"
    title = "Renew to join"
    default_detail = "Events are for members with an active plan. Renew your membership first."


class AlreadyRegistered(ProblemError):
    status_code = 409
    code = "already-registered"
    title = "Already going"
    default_detail = "This person already has a spot at this event."


class PaymentMethodRequired(ProblemError):
    status_code = 400
    code = "payment-required"
    title = "Take the payment"
    default_detail = "This event costs money. Record cash or an M-Pesa code for the spot."


class EventLocked(ProblemError):
    status_code = 409
    code = "event-locked"
    title = "Can't change that now"
    default_detail = "People have already registered, so this can't change."


class EventEnded(ProblemError):
    status_code = 409
    code = "event-ended"
    title = "The event is over"
    default_detail = "Past events don't change."


# --- Counting -------------------------------------------------------------------------------


def can_join(member: GymMembership) -> bool:
    """Whether they have the active membership that registering for events needs."""
    return has_access(gym=member.gym, on=gym_today(member.gym), user=member.user)


def spots_taken(event: Event) -> int:
    return EventRegistration.all_tenants.filter(event=event, state__in=LIVE_REGISTRATION_STATES).count()


def spots_left(event: Event, taken: int | None = None) -> int | None:
    if event.capacity is None:
        return None
    return max(event.capacity - (spots_taken(event) if taken is None else taken), 0)


def registration_open(event: Event, now: datetime | None = None) -> bool:
    return event.state == EventState.PUBLISHED and (now or timezone.now()) < event.closes_at


def live_registration(event: Event, member: GymMembership) -> EventRegistration | None:
    return EventRegistration.all_tenants.filter(event=event, member=member, state__in=LIVE_REGISTRATION_STATES).first()


# --- Creating and changing events -----------------------------------------------------------


def check_times(*, starts_at: datetime, ends_at: datetime, registration_closes_at: datetime | None) -> None:
    from rest_framework import serializers

    if ends_at <= starts_at:
        raise serializers.ValidationError({"ends_at": "Make it end after it starts."})
    if ends_at <= timezone.now():
        raise serializers.ValidationError({"ends_at": "Make it end in the future."})
    if registration_closes_at is not None and registration_closes_at > ends_at:
        raise serializers.ValidationError({"registration_closes_at": "Close registration by the time it ends."})


def change_event(event: Event, **changes: Any) -> Event:
    """Edit an event that hasn't ended. Price can't change once anyone has registered, and
    capacity can't drop below the number of spots taken."""
    with transaction.atomic():
        event = Event.objects.select_for_update().get(pk=event.pk)
        if event.ends_at <= timezone.now() or event.state == EventState.CANCELLED:
            raise EventEnded("Past and cancelled events don't change.")
        taken = spots_taken(event)
        anyone = EventRegistration.objects.filter(event=event).exclude(state=RegistrationState.LAPSED).exists()
        if "price_kes" in changes and changes["price_kes"] != event.price_kes and anyone:
            raise EventLocked("People have registered at the current price, so it can't change.")
        capacity = changes.get("capacity", event.capacity)
        if capacity is not None and capacity < taken:
            raise EventLocked(f"{taken} people are already going; the limit can't be lower than that.")
        before = (event.starts_at, event.ends_at, event.location)
        for name, value in changes.items():
            setattr(event, name, value)
        check_times(
            starts_at=event.starts_at, ends_at=event.ends_at, registration_closes_at=event.registration_closes_at
        )
        event.save()
        if event.state == EventState.PUBLISHED and before != (event.starts_at, event.ends_at, event.location):
            where = f" at {event.location}" if event.location else ""
            notify(
                gym=event.gym,
                users=_going(event),
                kind=NotificationKind.EVENT_CHANGE,
                title=f"{event.title} has changed",
                body=f"It's now {when(event)}{where}.",
                link="/me/events",
            )
    return event


def _going(event: Event) -> list[Any]:
    live = EventRegistration.objects.filter(event=event, state__in=LIVE_REGISTRATION_STATES)
    return [r.member.user for r in live.select_related("member__user")]


# --- Registering ----------------------------------------------------------------------------


def _locked(event: Event) -> Event:
    return Event.objects.select_for_update().get(pk=event.pk)


def _check_can_register(event: Event, member: GymMembership) -> None:
    if not registration_open(event):
        raise RegistrationClosed()
    if not can_join(member):
        raise MembershipRequired()


def _check_free_spot(event: Event) -> None:
    if spots_left(event) == 0:
        raise EventFull()


def _pending_prompt(registration: EventRegistration) -> Payment | None:
    return registration.payments.filter(
        state=PaymentState.PENDING, created_at__gt=timezone.now() - PROMPT_IN_PROGRESS
    ).first()


def register(event: Event, member: GymMembership, *, by: Any, phone_number: str = "") -> EventRegistration:
    """A member takes a spot. Free: they're going. Paid: an M-Pesa prompt goes to their phone
    and the spot is held until it's answered."""
    with transaction.atomic():
        event = _locked(event)
        _check_can_register(event, member)
        registration = live_registration(event, member)
        if registration is not None and registration.state == RegistrationState.GOING:
            raise AlreadyRegistered("You're already going.")
        if registration is not None and _pending_prompt(registration):
            raise PaymentInProgress("An M-Pesa prompt was just sent for this spot. Answer it, or wait two minutes.")
        if registration is None:
            _check_free_spot(event)
        if event.is_free:
            return EventRegistration.objects.create(
                gym=event.gym, event=event, member=member, price_kes=0, state=RegistrationState.GOING
            )
        account = payments.mpesa_account()
        if not phone_number:
            from rest_framework import serializers

            raise serializers.ValidationError({"phone_number": "Enter the M-Pesa phone number to prompt."})
        if registration is None:
            registration = EventRegistration.objects.create(
                gym=event.gym,
                event=event,
                member=member,
                price_kes=event.price_kes,
                state=RegistrationState.AWAITING_PAYMENT,
            )
        payments.prompt_for_event(registration, by=by, phone_number=phone_number, account=account)
    return registration


def register_at_desk(
    event: Event,
    member: GymMembership,
    *,
    by: Any,
    method: str = "",
    amount_kes: int | None = None,
    mpesa_receipt: str = "",
    phone_number: str = "",
) -> EventRegistration:
    """Staff give someone a spot, taking cash or an M-Pesa code if the event costs money."""
    with transaction.atomic():
        event = _locked(event)
        _check_can_register(event, member)
        registration = live_registration(event, member)
        if registration is not None and registration.state == RegistrationState.GOING:
            raise AlreadyRegistered()
        if registration is None:
            _check_free_spot(event)
        if event.is_free:
            return EventRegistration.objects.create(
                gym=event.gym, event=event, member=member, price_kes=0, state=RegistrationState.GOING
            )
        if not method or amount_kes is None:
            raise PaymentMethodRequired()
        if registration is None:
            registration = EventRegistration.objects.create(
                gym=event.gym,
                event=event,
                member=member,
                price_kes=event.price_kes,
                state=RegistrationState.AWAITING_PAYMENT,
            )
        payments.record_event_payment(
            registration,
            by=by,
            method=method,
            amount_kes=amount_kes,
            mpesa_receipt=mpesa_receipt,
            phone_number=phone_number,
        )
        registration.refresh_from_db()
    return registration


# --- Payments settling (called by payments.services, inside its transaction) ---------------


def payment_settled(payment: Payment, *, by: Any) -> None:
    """The money for a spot arrived. Normally the spot becomes theirs. If they no longer
    hold it (cancelled, or it lapsed and someone else took it), the money is owed back."""
    registration = EventRegistration.all_tenants.select_for_update().get(pk=cast("UUID", payment.registration_id))
    event = Event.all_tenants.select_for_update().get(pk=registration.event_id)
    note = f"Payment {payment.reference}"
    if registration.state == RegistrationState.AWAITING_PAYMENT:
        registration.confirm(by=by, reason=note)
        registration.save()
        payments.send_event_receipt(payment)
        return
    can_retake = (
        registration.state == RegistrationState.LAPSED
        and registration_open(event)
        and spots_left(event) != 0
        and live_registration(event, registration.member) is None
    )
    if can_retake:
        registration.retake(by=by, reason=f"{note} arrived late; a spot was still free")
        registration.save()
        payments.send_event_receipt(payment)
        return
    payment.owe_refund(reason="The spot was no longer available when the money arrived")
    payment.failure_reason = "Paid after the spot was gone. Send the money back."
    payment.save()
    person = registration.member.user
    payments.send_to_person(
        person,
        gym=event.gym,
        subject="We'll refund you",
        body=(
            f"{event.gym.name}: your KES {payment.amount_kes:,} for {event.title} arrived after the spot was gone. "
            f"We'll send it back. Ref {payment.reference}."
        ),
    )


def payment_failed(payment: Payment) -> None:
    """A prompt failed or timed out: free the spot, unless another payment is still on its way."""
    registration = EventRegistration.all_tenants.select_for_update().get(pk=cast("UUID", payment.registration_id))
    if registration.state != RegistrationState.AWAITING_PAYMENT:
        return
    if registration.payments.filter(state=PaymentState.PENDING).exists():
        return
    registration.lapse(reason=payment.failure_reason or "Payment didn't go through")
    registration.save()


# --- Cancelling -----------------------------------------------------------------------------


def _owe_refunds(registration: EventRegistration, *, by: Any, reason: str) -> int:
    count = 0
    for payment in registration.payments.select_for_update().filter(state=PaymentState.PAID):
        payment.owe_refund(by=by, reason=reason)
        payment.save()
        count += 1
    return count


def _paid_amount(registration: EventRegistration) -> int:
    return sum(p.amount_kes for p in registration.payments.filter(state=PaymentState.REFUND_DUE))


def cancel_registration(registration: EventRegistration, *, by: Any, reason: str, by_gym: bool) -> EventRegistration:
    """Give up a spot. `by_gym`: staff cancelled it, so any payment is owed back. Otherwise
    the member cancelled their own, and keeps no claim to the fee."""
    with transaction.atomic():
        registration = (
            EventRegistration.objects.select_for_update()
            .select_related("event", "member__user")
            .get(pk=registration.pk)
        )
        registration.cancel(by=by, reason=reason or ("Cancelled by the gym" if by_gym else "Cancelled by the member"))
        registration.save()
        if by_gym:
            refunds = _owe_refunds(registration, by=by, reason=reason or "Spot cancelled by the gym")
            event = registration.event
            back = f" We'll send back your KES {_paid_amount(registration):,}." if refunds else ""
            payments.send_to_person(
                registration.member.user,
                gym=event.gym,
                subject="Your spot was cancelled",
                body=f"{event.gym.name}: your spot at {event.title} was cancelled.{back}",
            )
    return registration


def cancel_event(event: Event, *, by: Any, reason: str) -> Event:
    """Call off the event: every spot is cancelled, paid ones are owed back, and everyone
    registered is told."""
    reason = (reason or "").strip()
    if not reason:
        raise ReasonRequired("Say why it's cancelled; everyone registered is told.")
    with transaction.atomic():
        event = _locked(event)
        event.cancel(by=by, reason=reason)
        event.save()
        live = EventRegistration.objects.select_for_update().filter(event=event, state__in=LIVE_REGISTRATION_STATES)
        told = []
        for registration in live.select_related("member__user"):
            told.append(registration.member.user)
            registration.cancel(by=by, reason=f"Event cancelled: {reason}")
            registration.save()
            refunds = _owe_refunds(registration, by=by, reason=f"Event cancelled: {reason}")
            back = f" We'll send back your KES {_paid_amount(registration):,}." if refunds else ""
            payments.send_to_person(
                registration.member.user,
                gym=event.gym,
                subject=f"{event.title} is cancelled",
                body=f"{event.gym.name}: {event.title} ({when(event)}) is cancelled. {reason.rstrip('.')}.{back}",
            )
        notify(
            gym=event.gym,
            users=told,
            kind=NotificationKind.EVENT_CANCELLED,
            title=f"{event.title} is cancelled",
            body=f"{reason.rstrip('.')}." + (" Anyone who paid gets their money back." if event.price_kes else ""),
            link="/me/events",
        )
    return event


def mark_refunded(payment: Payment, *, by: Any, note: str) -> Payment:
    """Staff sent an owed refund. `note` says how, e.g. the M-Pesa code of the refund."""
    note = (note or "").strip()
    if not note:
        raise ReasonRequired("Say how it was sent back, e.g. the M-Pesa code.")
    with transaction.atomic():
        payment = Payment.objects.select_for_update().get(pk=payment.pk)
        payment.mark_refunded(by=by, reason=note)
        payment.refund_note = note[:255]
        payment.save()
    return payment


# --- Words ----------------------------------------------------------------------------------


def when(event: Event) -> str:
    """Like "Sat 27 Dec, 07:00–13:00", or "1 Dec – 31 Dec" when it spans days (gym time)."""
    tz = ZoneInfo(event.gym.timezone)
    start, end = event.starts_at.astimezone(tz), event.ends_at.astimezone(tz)
    if start.date() == end.date():
        return f"{start:%a} {start.day} {start:%b}, {start:%H:%M}–{end:%H:%M}"
    return f"{start.day} {start:%b} – {end.day} {end:%b}"


def share_text(event: Event) -> str:
    """The announcement for the gym's own WhatsApp group (or anywhere else)."""
    gym = event.gym
    if event.state == EventState.CANCELLED:
        return f"{gym.name}: {event.title} ({when(event)}) is cancelled. Everyone who paid will get their money back."
    parts = [f"{gym.name}: {event.title}", when(event)]
    if event.location:
        parts.append(event.location)
    lines = [", ".join(parts) + "."]
    if event.description:
        lines.append(event.description)
    price = "Free for members" if event.is_free else f"KES {event.price_kes:,}"
    if event.capacity is not None:
        price += f", {event.capacity} spots"
    lines.append(f"{price}. Register in the app: {gym.site_url('/me/events')}")
    return "\n\n".join(lines)
