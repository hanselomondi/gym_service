"""Taking payments and turning them into paid periods.

Every way in starts from a **quote**: the plan the payer chose, how many periods, what that
costs and which dates it covers. The amount is the plan's price times the periods, never
typed. Cash and hand-entered M-Pesa codes must echo the quoted amount (the person taking the
money confirms they received exactly that); M-Pesa prompts ask the phone for it.

A payment becomes `paid` in one place, `_settle`. For a membership it creates the periods
through `subscriptions.services.add_period`; for an event spot it hands over to
`events.services.payment_settled`. Either way it queues the receipt. Safaricom's callback and the
status check can both arrive for the same prompt; row locks and the state machine make the
second one a no-op.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, cast

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.core import tenant_context
from apps.core.api.errors import ProblemError
from apps.messaging.models import Channel
from apps.messaging.services import send_message
from apps.subscriptions.models import Plan, PlanState, Seat, Subscription, SubscriptionPeriod, SubscriptionState
from apps.subscriptions.services import (
    SeatsFull,
    SubscriptionClosed,
    add_period,
    check_can_use,
    ensure_open,
    gym_today,
    next_period_start,
    period_end,
    resolve_renewal_plan,
    seats_used,
    valid_eligibility,
)

from .gateways import GatewayError, PromptResult, get_gateway
from .models import (
    MAX_PERIODS_PER_PAYMENT,
    MPESA_MAX_AMOUNT_KES,
    MpesaAccount,
    Payment,
    PaymentMethod,
    PaymentPurpose,
    PaymentState,
)

logger = logging.getLogger(__name__)

# A prompt nobody has answered after this long is given up on.
PROMPT_TIMEOUT = timedelta(minutes=10)
# Don't ask Daraja about the same prompt more often than this.
CHECK_INTERVAL = timedelta(seconds=5)
# A second prompt for the same membership is refused while the first may still be on the phone.
PROMPT_IN_PROGRESS = timedelta(minutes=2)


# --- Errors ---------------------------------------------------------------------------------


class AmountChanged(ProblemError):
    status_code = 409
    code = "amount-changed"
    title = "The amount has changed"
    default_detail = "The price changed since this was opened. Check the new amount and try again."


class StudentProofRunsOut(ProblemError):
    status_code = 409
    code = "proof-runs-out"
    title = "Student proof runs out first"
    default_detail = "The student proof ends before the last of these periods would start."


class MpesaNotSetUp(ProblemError):
    status_code = 409
    code = "mpesa-not-set-up"
    title = "M-Pesa isn't set up"
    default_detail = "This gym doesn't take M-Pesa payments in the app yet. Pay at the front desk."


class TooMuchForMpesa(ProblemError):
    status_code = 400
    code = "amount-too-large"
    title = "Too much for one M-Pesa payment"
    default_detail = f"M-Pesa allows up to KES {MPESA_MAX_AMOUNT_KES:,} in one payment. Pay for fewer periods."


class PaymentInProgress(ProblemError):
    status_code = 409
    code = "payment-in-progress"
    title = "A payment is already on its way"
    default_detail = "An M-Pesa prompt was just sent for this membership. Answer it, or wait two minutes."


class MpesaUnavailable(ProblemError):
    status_code = 502
    code = "mpesa-unavailable"
    title = "M-Pesa didn't take the request"
    default_detail = "M-Pesa can't be reached right now. Try again shortly."


class DuplicateMpesaCode(ProblemError):
    status_code = 409
    code = "duplicate-mpesa-code"
    title = "M-Pesa code already used"
    default_detail = "A payment with this M-Pesa code is already recorded."


class ReasonRequired(ProblemError):
    status_code = 400
    code = "reason-required"
    title = "Say why"
    default_detail = "Give a reason; it's kept in the log."


# --- Quotes ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Quote:
    plan: Plan
    period_count: int
    price_kes: int
    amount_kes: int
    starts_on: date
    ends_on: date


@dataclass(frozen=True)
class PlanOption:
    plan: Plan
    available: bool
    reason: str = ""


def _seats_needed(sub: Subscription, plan: Plan) -> int:
    # A one-seat plan always covers the holder, so their seat counts even if they gave it away.
    return seats_used(sub, holder_uses_seat=True if plan.max_seats == 1 else None)


def payable_plans(sub: Subscription, *, include_private: bool, today: date | None = None) -> list[PlanOption]:
    """Plans the payer may choose, with why any of them can't be chosen right now.

    Members see the gym's public plans and the plan they're on; staff see every active plan.
    """
    today = today or gym_today(sub.gym)
    plans = Plan.objects.filter(state=PlanState.ACTIVE)
    if not include_private:
        plans = plans.filter(is_public=True) | plans.filter(pk=sub.plan_id)
    starts_on = next_period_start(sub, today)
    has_proof = valid_eligibility(sub.holder, starts_on) is not None
    options = []
    for plan in plans.distinct().order_by("price_kes", "name"):
        if plan.eligibility and not has_proof:
            options.append(PlanOption(plan, False, "Needs valid student proof"))
        elif _seats_needed(sub, plan) > plan.max_seats:
            options.append(PlanOption(plan, False, f"Covers {plan.max_seats}; more people are on this membership"))
        else:
            options.append(PlanOption(plan, True))
    return options


def default_plan(sub: Subscription, today: date | None = None) -> Plan:
    """What renewing would normally use: the current plan, its replacement, or graduation."""
    return resolve_renewal_plan(sub, today or gym_today(sub.gym)).plan


def quote(sub: Subscription, *, plan: Plan | None = None, period_count: int = 1, today: date | None = None) -> Quote:
    """What paying for `period_count` periods of `plan` costs and covers. Raises if not allowed."""
    ensure_open(sub)
    today = today or gym_today(sub.gym)
    plan = plan or default_plan(sub, today)
    if not 1 <= period_count <= MAX_PERIODS_PER_PAYMENT:
        raise ValueError(f"period_count must be 1–{MAX_PERIODS_PER_PAYMENT}")

    starts_on = next_period_start(sub, today)
    check_can_use(plan, sub.holder, starts_on)
    if _seats_needed(sub, plan) > plan.max_seats:
        raise SeatsFull(f"{plan.name} covers {plan.max_seats}; remove people from this membership first.")

    period_starts = [starts_on]
    for _ in range(period_count - 1):
        period_starts.append(period_end(period_starts[-1], plan.duration_count, plan.duration_unit) + timedelta(days=1))
    ends_on = period_end(period_starts[-1], plan.duration_count, plan.duration_unit)

    if plan.eligibility:
        proof = valid_eligibility(sub.holder, starts_on)
        if proof is not None and proof.valid_until is not None and period_starts[-1] > proof.valid_until:
            fits = sum(1 for start in period_starts if start <= proof.valid_until)
            raise StudentProofRunsOut(
                f"The student proof ends on {proof.valid_until:%d %b %Y}. Pay for up to {fits} "
                f"period{'s' if fits != 1 else ''} on {plan.name}."
            )

    return Quote(
        plan=plan,
        period_count=period_count,
        price_kes=plan.price_kes,
        amount_kes=plan.price_kes * period_count,
        starts_on=starts_on,
        ends_on=ends_on,
    )


# --- Settling --------------------------------------------------------------------------------


def _settle(payment: Payment, *, by: Any, receipt: str = "", reason: str = "") -> None:
    """Mark a locked payment paid and give the payer what it bought. Idempotent."""
    if payment.state in (PaymentState.PAID, PaymentState.REFUND_DUE, PaymentState.REFUNDED):
        if receipt and not payment.mpesa_receipt:
            payment.mpesa_receipt = receipt
            payment.save(update_fields=["mpesa_receipt", "updated_at"])
        return
    if payment.state == PaymentState.PENDING:
        payment.confirm(by=by, reason=reason or "Paid")
    elif payment.state == PaymentState.FAILED:
        payment.confirm_late(by=by, reason=reason or "M-Pesa confirmed after the prompt was given up on")
    else:
        logger.error("Payment %s is %s and can't be settled", payment.pk, payment.state)
        return
    payment.paid_at = timezone.now()
    payment.failure_reason = ""
    if receipt:
        payment.mpesa_receipt = receipt
    payment.save()

    if payment.purpose == PaymentPurpose.EVENT:
        from apps.events.services import payment_settled

        payment_settled(payment, by=by)
        return

    try:
        for _ in range(payment.period_count):
            add_period(
                cast("Subscription", payment.subscription),
                by=by,
                plan=payment.plan,
                price_kes=payment.price_kes,
                payment=payment,
                reason=f"Payment {payment.reference}",
            )
    except SubscriptionClosed:
        # The money arrived after the membership was cancelled. Keep the record; a person
        # has to refund it or start a new membership.
        logger.error("Payment %s arrived for cancelled subscription %s", payment.pk, payment.subscription_id)
        payment.failure_reason = "Paid after the membership was cancelled. Refund it or start a new membership."
        payment.save(update_fields=["failure_reason", "updated_at"])
        return
    _send_receipt(payment)


def paid_how(payment: Payment) -> str:
    return {
        PaymentMethod.CASH: "in cash",
        PaymentMethod.MPESA_PROMPT: f"by M-Pesa {payment.mpesa_receipt}".rstrip(),
        PaymentMethod.MPESA_CODE: f"by M-Pesa {payment.mpesa_receipt}",
    }[PaymentMethod(payment.method)]


def send_to_person(person: Any, *, gym: Any, subject: str, body: str) -> None:
    """By SMS if they have a phone number, otherwise by email."""
    if person.phone_number:
        send_message(gym=gym, channel=Channel.SMS, to=person.phone_number, body=body)
    elif person.email:
        send_message(gym=gym, channel=Channel.EMAIL, to=person.email, subject=subject, body=body)


def _send_receipt(payment: Payment) -> None:
    sub = cast("Subscription", payment.subscription)
    periods = list(payment.periods.order_by("starts_on"))
    covers = f" It covers {periods[0].starts_on:%d %b} to {periods[-1].ends_on:%d %b %Y}." if periods else ""
    body = (
        f"{sub.gym.name}: we received KES {payment.amount_kes:,} {paid_how(payment)} for {payment.plan.name}."  # type: ignore[union-attr]
        f"{covers} Receipt {payment.reference}."
    )
    send_to_person(sub.holder, gym=sub.gym, subject="Payment received", body=body)


def _fail(payment: Payment, *, reason: str) -> None:
    if payment.state != PaymentState.PENDING:
        return
    payment.fail(reason=reason)
    payment.failure_reason = reason[:255]
    payment.save()
    if payment.purpose == PaymentPurpose.EVENT:
        from apps.events.services import payment_failed

        payment_failed(payment)


# --- Cash and hand-entered M-Pesa codes -----------------------------------------------------


@transaction.atomic
def record_payment(
    sub: Subscription,
    *,
    by: Any,
    method: str,
    plan: Plan | None,
    period_count: int,
    amount_kes: int,
    mpesa_receipt: str = "",
    phone_number: str = "",
) -> Payment:
    """Record money already received at the front desk: cash, or an M-Pesa code."""
    if method not in (PaymentMethod.CASH, PaymentMethod.MPESA_CODE):
        raise ValueError(f"Can't record a {method} payment by hand")
    sub = Subscription.objects.select_for_update().select_related("holder", "gym", "plan").get(pk=sub.pk)
    q = quote(sub, plan=plan, period_count=period_count)
    if amount_kes != q.amount_kes:
        raise AmountChanged(
            f"{q.period_count} period(s) of {q.plan.name} is KES {q.amount_kes:,}, not KES {amount_kes:,}."
        )
    if mpesa_receipt and Payment.objects.filter(mpesa_receipt=mpesa_receipt).exists():
        raise DuplicateMpesaCode()

    payment = Payment(
        gym=sub.gym,
        subscription=sub,
        plan=q.plan,
        period_count=q.period_count,
        price_kes=q.price_kes,
        amount_kes=q.amount_kes,
        method=method,
        mpesa_receipt=mpesa_receipt,
        phone_number=phone_number,
        recorded_by=by,
    )
    try:
        with transaction.atomic():
            payment.save()
    except IntegrityError as exc:
        raise DuplicateMpesaCode() from exc
    _settle(payment, by=by, reason="Cash received" if method == PaymentMethod.CASH else "M-Pesa code entered")
    return payment


# --- M-Pesa prompts ------------------------------------------------------------------------


def _callback_url(payment: Payment) -> str:
    base = settings.MPESA_CALLBACK_BASE_URL or "https://example.com"  # Daraja insists on HTTPS
    return f"{base}/api/v1/payments/mpesa/callback/{payment.callback_token}/"


@transaction.atomic
def request_prompt(sub: Subscription, *, by: Any, plan: Plan | None, period_count: int, phone_number: str) -> Payment:
    """Send an M-Pesa prompt to `phone_number` (E.164) for the quoted amount."""
    sub = Subscription.objects.select_for_update().select_related("holder", "gym", "plan").get(pk=sub.pk)
    account = mpesa_account()
    q = quote(sub, plan=plan, period_count=period_count)
    if q.amount_kes > MPESA_MAX_AMOUNT_KES:
        raise TooMuchForMpesa()
    if Payment.objects.filter(
        subscription=sub,
        method=PaymentMethod.MPESA_PROMPT,
        state=PaymentState.PENDING,
        created_at__gt=timezone.now() - PROMPT_IN_PROGRESS,
    ).exists():
        raise PaymentInProgress()

    payment = Payment.objects.create(
        gym=sub.gym,
        subscription=sub,
        plan=q.plan,
        period_count=q.period_count,
        price_kes=q.price_kes,
        amount_kes=q.amount_kes,
        method=PaymentMethod.MPESA_PROMPT,
        phone_number=phone_number,
        recorded_by=by,
    )
    return _send_prompt(payment, account)


def mpesa_account() -> MpesaAccount:
    """The current gym's M-Pesa account, if it takes payments in the app."""
    account = MpesaAccount.objects.filter(is_enabled=True).first()
    if account is None:
        raise MpesaNotSetUp()
    return account


def _send_prompt(payment: Payment, account: MpesaAccount) -> Payment:
    """Ask the phone to pay. Call inside the transaction that created `payment`."""
    try:
        sent = get_gateway().send_prompt(
            account,
            phone=payment.phone_number,
            amount_kes=payment.amount_kes,
            reference=payment.reference,
            description=payment.gym.name,
            callback_url=_callback_url(payment),
        )
    except GatewayError as exc:
        raise MpesaUnavailable(str(exc)) from exc  # rolls the payment back too
    payment.checkout_request_id = sent.checkout_request_id
    payment.merchant_request_id = sent.merchant_request_id
    payment.save(update_fields=["checkout_request_id", "merchant_request_id", "updated_at"])
    return payment


# --- Event spots ---------------------------------------------------------------------------
# The spot is created and locked by `events.services`, which calls these in its transaction.


def _event_payment(registration: Any, *, by: Any, method: str, phone_number: str, mpesa_receipt: str = "") -> Payment:
    return Payment(
        gym=registration.gym,
        purpose=PaymentPurpose.EVENT,
        registration=registration,
        period_count=1,
        price_kes=registration.price_kes,
        amount_kes=registration.price_kes,
        method=method,
        phone_number=phone_number,
        mpesa_receipt=mpesa_receipt,
        recorded_by=by,
    )


def prompt_for_event(registration: Any, *, by: Any, phone_number: str, account: MpesaAccount) -> Payment:
    """Send an M-Pesa prompt for a spot that's waiting for payment."""
    if registration.price_kes > MPESA_MAX_AMOUNT_KES:
        raise TooMuchForMpesa()
    payment = _event_payment(registration, by=by, method=PaymentMethod.MPESA_PROMPT, phone_number=phone_number)
    payment.save()
    return _send_prompt(payment, account)


def record_event_payment(
    registration: Any, *, by: Any, method: str, amount_kes: int, mpesa_receipt: str = "", phone_number: str = ""
) -> Payment:
    """Money for a spot received at the front desk: cash, or an M-Pesa code."""
    if method not in (PaymentMethod.CASH, PaymentMethod.MPESA_CODE):
        raise ValueError(f"Can't record a {method} payment by hand")
    if amount_kes != registration.price_kes:
        raise AmountChanged(f"A spot is KES {registration.price_kes:,}, not KES {amount_kes:,}.")
    if mpesa_receipt and Payment.objects.filter(mpesa_receipt=mpesa_receipt).exists():
        raise DuplicateMpesaCode()
    payment = _event_payment(registration, by=by, method=method, phone_number=phone_number, mpesa_receipt=mpesa_receipt)
    try:
        with transaction.atomic():
            payment.save()
    except IntegrityError as exc:
        raise DuplicateMpesaCode() from exc
    _settle(payment, by=by, reason="Cash received" if method == PaymentMethod.CASH else "M-Pesa code entered")
    return payment


def send_event_receipt(payment: Payment) -> None:
    registration = payment.registration
    person = registration.member.user  # type: ignore[union-attr]
    event = registration.event  # type: ignore[union-attr]
    body = (
        f"{payment.gym.name}: we received KES {payment.amount_kes:,} {paid_how(payment)} for your spot at "
        f"{event.title}. Receipt {payment.reference}."
    )
    send_to_person(person, gym=payment.gym, subject="Payment received", body=body)


def _apply_result(payment: Payment, result: PromptResult) -> None:
    if result.paid:
        if result.amount_kes is not None and result.amount_kes != payment.amount_kes:
            logger.error(
                "M-Pesa reported KES %s for payment %s, which asked for KES %s; not settling",
                result.amount_kes,
                payment.pk,
                payment.amount_kes,
            )
            return
        _settle(payment, by=None, receipt=result.receipt, reason="M-Pesa confirmed")
    else:
        _fail(payment, reason=result.description)


def handle_callback(token: str, payload: Any) -> None:
    """Safaricom's answer to a prompt. Never raises: Safaricom only needs to hear "received".

    The token in the URL is a secret only Safaricom has seen; the checkout id must match too.
    """
    try:
        result = get_gateway().parse_callback(payload)
    except GatewayError:
        logger.warning("Ignoring an M-Pesa callback that isn't one")
        return
    with tenant_context.all_tenants(), transaction.atomic():
        payment = Payment.all_tenants.select_for_update().select_related("gym").filter(callback_token=token).first()
        if payment is None or payment.checkout_request_id != result.checkout_request_id:
            logger.warning("Ignoring an M-Pesa callback for an unknown payment")
            return
        with tenant_context.use_gym(payment.gym):
            _apply_result(payment, result)


def check_payment(payment: Payment, *, now: Any = None) -> Payment:
    """Settle a pending prompt by asking M-Pesa, for when the callback is late or can't reach
    us (always, on a laptop). Gives up after `PROMPT_TIMEOUT`. Safe to call often."""
    now = now or timezone.now()
    if payment.state != PaymentState.PENDING or payment.method != PaymentMethod.MPESA_PROMPT:
        return payment
    if payment.last_checked_at and now - payment.last_checked_at < CHECK_INTERVAL:
        return payment
    with transaction.atomic():
        payment = Payment.objects.select_for_update().select_related("gym").get(pk=payment.pk)
        if payment.state != PaymentState.PENDING:
            return payment
        payment.last_checked_at = now
        payment.save(update_fields=["last_checked_at", "updated_at"])
        account = MpesaAccount.objects.filter(gym=payment.gym).first()
        result = None
        if account is not None and payment.checkout_request_id:
            try:
                result = get_gateway().query(account, payment.checkout_request_id)
            except GatewayError:
                result = None
        if result is not None:
            _apply_result(payment, result)
        elif now - payment.created_at > PROMPT_TIMEOUT:
            _fail(payment, reason="No answer from M-Pesa. If money left the phone, record the M-Pesa code.")
    return payment


def check_stale_payments(*, now: Any = None) -> int:
    """For the scheduled job: check every pending prompt older than a minute, in all gyms."""
    now = now or timezone.now()
    count = 0
    with tenant_context.all_tenants():
        pending = list(
            Payment.all_tenants.filter(
                state=PaymentState.PENDING,
                method=PaymentMethod.MPESA_PROMPT,
                created_at__lt=now - timedelta(minutes=1),
            ).select_related("gym")
        )
    for payment in pending:
        with tenant_context.use_gym(payment.gym):
            check_payment(payment, now=now)
            count += 1
    return count


# --- Voiding ---------------------------------------------------------------------------------


def void_payment(payment: Payment, *, by: Any, reason: str, today: date | None = None) -> Payment:
    """Undo a payment recorded by mistake: remove the periods it bought and move the paid-until
    date back. The payment and its periods stay in the history. M-Pesa money isn't sent back
    by this; refund it in M-Pesa."""
    reason = (reason or "").strip()
    if not reason:
        raise ReasonRequired()
    with transaction.atomic():
        sub = Subscription.objects.select_for_update().select_related("gym").get(pk=payment.subscription_id)
        payment = Payment.objects.select_for_update().get(pk=payment.pk)
        payment.void(by=by, reason=reason)  # checks it's the latest paid payment
        payment.save()

        periods = list(payment.periods.all())
        Seat.objects.filter(period__in=periods).delete()
        for period in periods:
            period._change_reason = f"Payment {payment.reference} voided: {reason}"  # type: ignore[attr-defined]
            period.delete()

        latest = SubscriptionPeriod.objects.filter(subscription=sub).order_by("-ends_on").first()
        sub.ends_on = latest.ends_on if latest else None
        if latest and sub.plan_id == payment.plan_id and latest.plan_id != payment.plan_id:
            sub.plan = latest.plan  # the voided payment was what switched plans
        today = today or gym_today(sub.gym)
        note = f"Payment {payment.reference} voided"
        if latest is None and sub.state in (SubscriptionState.ACTIVE, SubscriptionState.EXPIRED):
            sub.unpay(by=by, reason=note)
        elif sub.state == SubscriptionState.ACTIVE and sub.ends_on is not None and sub.ends_on < today:
            sub.expire(by=by, reason=note)
        sub._change_reason = note  # type: ignore[attr-defined]
        sub.save()
    return payment
