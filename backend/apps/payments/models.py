"""Money in: cash at the front desk and M-Pesa, and each gym's M-Pesa account.

A **Payment** pays for one of two things (`purpose`):

* a membership: one or more periods of a subscription, on the plan the payer chose. The
  amount is the plan's price times the number of periods. Once `paid`, `services` creates
  its periods (`SubscriptionPeriod.payment`).
* an event spot (`registration`): the event's price, once. Once `paid`, the spot is theirs.

Nobody types an amount.

    pending --confirm--> paid --void--> voided
    pending --fail--> failed --confirm_late--> paid
    paid --owe_refund--> refund_due --mark_refunded--> refunded   (event spots only)

Cash and hand-entered M-Pesa codes are created `paid`. M-Pesa prompts (STK Push) start
`pending` and are settled by Safaricom's callback or, if that never arrives, by asking
Daraja for their status. `void` and `mark_refunded` are run by people; the rest run from
services. The app can't send M-Pesa money back: staff send a refund themselves, then mark it.
"""

from __future__ import annotations

import secrets
from typing import Any

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django_fsm import ConcurrentTransitionMixin, FSMField, transition
from simple_history.models import HistoricalRecords

from apps.core.encryption import EncryptedTextField
from apps.core.fsm import requires_role
from apps.core.models import TenantScopedModel
from apps.tenancy.models import Role

MAX_PERIODS_PER_PAYMENT = 12
# Safaricom's limit for one M-Pesa transaction.
MPESA_MAX_AMOUNT_KES = 250_000

_admin = requires_role(Role.ADMIN)
_staff = requires_role(Role.ADMIN, Role.STAFF)


def _system_only(instance: Any, user: Any) -> bool:
    """For transitions only services run (Safaricom's answer arriving), never a person."""
    return False


# --- Choices ----------------------------------------------------------------------------


class PaymentMethod(models.TextChoices):
    CASH = "cash", "Cash"
    MPESA_PROMPT = "mpesa_prompt", "M-Pesa prompt"
    MPESA_CODE = "mpesa_code", "M-Pesa code"


class PaymentPurpose(models.TextChoices):
    MEMBERSHIP = "membership", "Membership"
    EVENT = "event", "Event"


class PaymentState(models.TextChoices):
    PENDING = "pending", "Waiting for M-Pesa"
    PAID = "paid", "Paid"
    FAILED = "failed", "Failed"
    VOIDED = "voided", "Voided"
    REFUND_DUE = "refund_due", "Refund to send"
    REFUNDED = "refunded", "Refunded"


# The money arrived and hasn't been given back: what revenue and cashing up count.
MONEY_IN_STATES = [PaymentState.PAID, PaymentState.REFUND_DUE]


class ShortcodeType(models.TextChoices):
    PAYBILL = "paybill", "Paybill"
    TILL = "till", "Till (Buy Goods)"


class MpesaEnvironment(models.TextChoices):
    SANDBOX = "sandbox", "Sandbox"
    PRODUCTION = "production", "Production"


mpesa_receipt_validator = RegexValidator(r"^[A-Z0-9]{10}$", "An M-Pesa code is 10 letters and digits, like SLK4H7XY2Q.")


# --- M-Pesa account ----------------------------------------------------------------------


class MpesaAccount(TenantScopedModel):
    """A gym's own Paybill or Till on Safaricom's Daraja API. Money goes straight to the gym.

    The keys come from the gym's Daraja app (Go Live) and are stored encrypted. Until the
    gym Settings screen exists, the platform operator enters them in Django admin.
    """

    shortcode_type = models.CharField(max_length=10, choices=ShortcodeType.choices, default=ShortcodeType.PAYBILL)
    shortcode = models.CharField(
        max_length=10,
        validators=[RegexValidator(r"^\d{5,10}$", "Digits only.")],
        help_text="Paybill number, or for a Till the store number Daraja gave you.",
    )
    till_number = models.CharField(
        max_length=10,
        blank=True,
        validators=[RegexValidator(r"^\d{5,10}$", "Digits only.")],
        help_text="Till only: the number customers pay to, if it differs from the store number.",
    )
    environment = models.CharField(max_length=10, choices=MpesaEnvironment.choices, default=MpesaEnvironment.SANDBOX)
    consumer_key = EncryptedTextField()
    consumer_secret = EncryptedTextField()
    passkey = EncryptedTextField(help_text="The Lipa na M-Pesa Online passkey.")
    is_enabled = models.BooleanField(default=True, help_text="Off: members can't start M-Pesa payments.")

    history = HistoricalRecords(excluded_fields=["consumer_key", "consumer_secret", "passkey"])

    class Meta:
        verbose_name = "M-Pesa account"
        constraints = [models.UniqueConstraint(fields=["gym"], name="one_mpesa_account_per_gym")]

    def __str__(self) -> str:
        return f"{self.get_shortcode_type_display()} {self.shortcode} ({self.environment})"

    @property
    def party_b(self) -> str:
        """Where the money goes: the Paybill, or the Till number for Buy Goods."""
        if self.shortcode_type == ShortcodeType.TILL:
            return self.till_number or self.shortcode
        return self.shortcode


# --- Payment ----------------------------------------------------------------------------

_REFERENCE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"  # no 0/O, 1/I


def new_reference() -> str:
    """A short receipt number people can read out, like P7K2QH9M."""
    return "P" + "".join(secrets.choice(_REFERENCE_ALPHABET) for _ in range(7))


def new_callback_token() -> str:
    return secrets.token_urlsafe(32)


def _is_latest_paid(payment: Any) -> bool:
    """Only a subscription's most recent paid payment can be voided: its periods are last.
    Event payments aren't voided; staff cancel the spot instead."""
    if payment.subscription_id is None:
        return False
    return not (
        Payment.all_tenants.filter(subscription_id=payment.subscription_id, state=PaymentState.PAID)
        .filter(paid_at__gt=payment.paid_at)
        .exists()
    )


class Payment(ConcurrentTransitionMixin, TenantScopedModel):
    purpose = models.CharField(max_length=12, choices=PaymentPurpose.choices, default=PaymentPurpose.MEMBERSHIP)
    subscription = models.ForeignKey(
        "subscriptions.Subscription",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="payments",
        help_text="Membership payments only.",
    )
    plan = models.ForeignKey(
        "subscriptions.Plan",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        help_text="Membership payments only: the plan paid for.",
    )
    registration = models.ForeignKey(
        "events.EventRegistration",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="payments",
        help_text="Event payments only: the spot paid for.",
    )
    period_count = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(MAX_PERIODS_PER_PAYMENT)]
    )
    price_kes = models.PositiveIntegerField(help_text="Price of one period, or of the event spot, when paid.")
    amount_kes = models.PositiveIntegerField()
    method = models.CharField(max_length=20, choices=PaymentMethod.choices)
    state = FSMField(default=PaymentState.PENDING, choices=PaymentState.choices, protected=True)
    reference = models.CharField(max_length=8, default=new_reference, help_text="Our receipt number.")

    phone_number = models.CharField(max_length=20, blank=True, help_text="M-Pesa: the paying phone, E.164.")
    mpesa_receipt = models.CharField(max_length=10, blank=True, validators=[mpesa_receipt_validator])
    checkout_request_id = models.CharField(max_length=100, blank=True)
    merchant_request_id = models.CharField(max_length=100, blank=True)
    callback_token = models.CharField(max_length=64, default=new_callback_token, editable=False)
    last_checked_at = models.DateTimeField(null=True, blank=True)
    failure_reason = models.CharField(max_length=255, blank=True)
    refund_note = models.CharField(
        max_length=255, blank=True, help_text="How the refund was sent, e.g. its M-Pesa code."
    )

    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        help_text="Who took the cash or entered the code, or who sent the prompt.",
    )
    paid_at = models.DateTimeField(null=True, blank=True)

    history = HistoricalRecords(excluded_fields=["callback_token"])

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["gym", "reference"], name="uniq_payment_reference"),
            models.UniqueConstraint(
                fields=["gym", "mpesa_receipt"], condition=~models.Q(mpesa_receipt=""), name="uniq_mpesa_receipt"
            ),
            models.UniqueConstraint(
                fields=["checkout_request_id"],
                condition=~models.Q(checkout_request_id=""),
                name="uniq_checkout_request",
            ),
            models.UniqueConstraint(fields=["callback_token"], name="uniq_callback_token"),
            models.CheckConstraint(
                condition=models.Q(amount_kes=models.F("price_kes") * models.F("period_count")),
                name="payment_amount_is_price_times_periods",
            ),
            models.CheckConstraint(condition=models.Q(state__in=PaymentState.values), name="payment_state_valid"),
            models.CheckConstraint(condition=models.Q(method__in=PaymentMethod.values), name="payment_method_valid"),
            models.CheckConstraint(condition=models.Q(purpose__in=PaymentPurpose.values), name="payment_purpose_valid"),
            models.CheckConstraint(
                condition=models.Q(
                    purpose=PaymentPurpose.MEMBERSHIP,
                    subscription__isnull=False,
                    plan__isnull=False,
                    registration__isnull=True,
                )
                | models.Q(
                    purpose=PaymentPurpose.EVENT,
                    subscription__isnull=True,
                    plan__isnull=True,
                    registration__isnull=False,
                    period_count=1,
                ),
                name="payment_pays_for_one_thing",
            ),
        ]
        indexes = [
            models.Index(fields=["gym", "state", "created_at"]),
            models.Index(fields=["subscription", "state"]),
        ]

    def __str__(self) -> str:
        return f"{self.reference}: KES {self.amount_kes} {self.method} ({self.state})"

    @transition(field=state, source=PaymentState.PENDING, target=PaymentState.PAID, permission=_system_only)
    def confirm(self, *, by: object = None, reason: str = "") -> None:
        pass

    @transition(field=state, source=PaymentState.PENDING, target=PaymentState.FAILED, permission=_system_only)
    def fail(self, *, by: object = None, reason: str = "") -> None:
        pass

    @transition(field=state, source=PaymentState.FAILED, target=PaymentState.PAID, permission=_system_only)
    def confirm_late(self, *, by: object = None, reason: str = "") -> None:
        """Safaricom said yes after we had given up on the prompt: the money arrived."""

    @transition(
        field=state,
        source=PaymentState.PAID,
        target=PaymentState.VOIDED,
        permission=_admin,
        conditions=[_is_latest_paid],
    )
    def void(self, *, by: object = None, reason: str = "") -> None:
        """Run through `services.void_payment`, which also removes the periods it paid for."""

    @transition(field=state, source=PaymentState.PAID, target=PaymentState.REFUND_DUE, permission=_system_only)
    def owe_refund(self, *, by: object = None, reason: str = "") -> None:
        """The gym cancelled what this paid for, so the money goes back."""

    @transition(field=state, source=PaymentState.REFUND_DUE, target=PaymentState.REFUNDED, permission=_staff)
    def mark_refunded(self, *, by: object = None, reason: str = "") -> None:
        """Staff sent the money back (in M-Pesa or cash). Run through `events.services`."""
