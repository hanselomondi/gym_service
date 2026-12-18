"""M-Pesa gateways: how we ask a phone to pay and learn whether it did.

Services depend only on `MpesaGateway`; `MPESA_GATEWAY` picks the implementation:

* `daraja`: Safaricom's Daraja API (STK Push, its status query, its callback format),
  sandbox or production per gym account.
* `fake`: no network. For local runs and e2e: a prompt is "approved" a few seconds after it
  is sent, unless the phone number ends in 000, which declines.

To add a provider, subclass `MpesaGateway` and add it to `GATEWAYS`.
"""

from __future__ import annotations

import base64
import logging
import secrets
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from .models import MpesaAccount, MpesaEnvironment, ShortcodeType

logger = logging.getLogger(__name__)

NAIROBI = ZoneInfo("Africa/Nairobi")


class GatewayError(Exception):
    """The provider refused the request or could not be reached. The message is safe to show."""


@dataclass(frozen=True)
class PromptSent:
    checkout_request_id: str
    merchant_request_id: str


@dataclass(frozen=True)
class PromptResult:
    """Safaricom's final answer about a prompt."""

    checkout_request_id: str
    paid: bool
    result_code: str
    description: str
    receipt: str = ""
    amount_kes: int | None = None
    phone: str = ""
    paid_at: datetime | None = None


class MpesaGateway(ABC):
    @abstractmethod
    def send_prompt(
        self,
        account: MpesaAccount,
        *,
        phone: str,
        amount_kes: int,
        reference: str,
        description: str,
        callback_url: str,
    ) -> PromptSent:
        """Ask `phone` (E.164) to approve paying `amount_kes`. Raises `GatewayError`."""

    @abstractmethod
    def query(self, account: MpesaAccount, checkout_request_id: str) -> PromptResult | None:
        """The prompt's final result, or None while the payer hasn't answered yet."""

    @abstractmethod
    def parse_callback(self, payload: Any) -> PromptResult:
        """Read the provider's callback body. Raises `GatewayError` if it isn't one."""


# --- Daraja --------------------------------------------------------------------------------

HOSTS: dict[str, str] = {
    MpesaEnvironment.SANDBOX: "https://sandbox.safaricom.co.ke",
    MpesaEnvironment.PRODUCTION: "https://api.safaricom.co.ke",
}
# Daraja's way of saying "no answer yet" from the status query.
STILL_PROCESSING = "500.001.1001"
# Result codes people see, in our words.
RESULT_MESSAGES = {
    "0": "Paid.",
    "1": "Not enough money in the M-Pesa account.",
    "1001": "Another M-Pesa payment was in progress on that phone. Try again in a minute.",
    "1019": "The prompt expired before it was answered.",
    "1025": "M-Pesa couldn't send the prompt. Try again.",
    "1032": "The prompt was cancelled on the phone.",
    "1037": "The phone couldn't be reached, or the prompt wasn't answered in time.",
    "2001": "The M-Pesa PIN was wrong.",
}


def result_message(code: str, fallback: str = "") -> str:
    return RESULT_MESSAGES.get(code) or fallback or f"M-Pesa declined the payment (code {code})."


class DarajaGateway(MpesaGateway):
    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self._transport = transport

    def _client(self, account: MpesaAccount) -> httpx.Client:
        return httpx.Client(base_url=HOSTS[account.environment], timeout=30, transport=self._transport)

    def _token(self, account: MpesaAccount, http: httpx.Client) -> str:
        key = f"daraja-token:{account.pk}:{account.environment}"
        token = cache.get(key)
        if token:
            return str(token)
        try:
            res = http.get(
                "/oauth/v1/generate",
                params={"grant_type": "client_credentials"},
                auth=(account.consumer_key, account.consumer_secret),
            )
        except httpx.HTTPError as exc:
            raise GatewayError("M-Pesa can't be reached right now. Try again shortly.") from exc
        if res.status_code != 200:
            logger.error("Daraja token request for %s failed: HTTP %s %s", account.pk, res.status_code, res.text[:200])
            raise GatewayError("The gym's M-Pesa setup was refused by Safaricom. Tell the gym.")
        body = res.json()
        token = body["access_token"]
        # Tokens last an hour; refresh a little early.
        cache.set(key, token, max(int(body.get("expires_in", 3599)) - 120, 60))
        return str(token)

    @staticmethod
    def _password(account: MpesaAccount, timestamp: str) -> str:
        return base64.b64encode(f"{account.shortcode}{account.passkey}{timestamp}".encode()).decode()

    @staticmethod
    def _timestamp() -> str:
        return timezone.now().astimezone(NAIROBI).strftime("%Y%m%d%H%M%S")

    def _post(self, account: MpesaAccount, path: str, body: dict[str, Any]) -> httpx.Response:
        with self._client(account) as http:
            token = self._token(account, http)
            try:
                return http.post(path, json=body, headers={"Authorization": f"Bearer {token}"})
            except httpx.HTTPError as exc:
                raise GatewayError("M-Pesa can't be reached right now. Try again shortly.") from exc

    def send_prompt(
        self,
        account: MpesaAccount,
        *,
        phone: str,
        amount_kes: int,
        reference: str,
        description: str,
        callback_url: str,
    ) -> PromptSent:
        timestamp = self._timestamp()
        msisdn = phone.lstrip("+")
        till = account.shortcode_type == ShortcodeType.TILL
        res = self._post(
            account,
            "/mpesa/stkpush/v1/processrequest",
            {
                "BusinessShortCode": account.shortcode,
                "Password": self._password(account, timestamp),
                "Timestamp": timestamp,
                "TransactionType": "CustomerBuyGoodsOnline" if till else "CustomerPayBillOnline",
                "Amount": amount_kes,
                "PartyA": msisdn,
                "PartyB": account.party_b,
                "PhoneNumber": msisdn,
                "CallBackURL": callback_url,
                "AccountReference": reference[:12],
                "TransactionDesc": description[:13],
            },
        )
        body = _json(res)
        if res.status_code != 200 or str(body.get("ResponseCode")) != "0":
            logger.warning("Daraja STK Push refused: HTTP %s %s", res.status_code, res.text[:300])
            raise GatewayError(
                body.get("errorMessage") or body.get("ResponseDescription") or "M-Pesa refused the request."
            )
        return PromptSent(
            checkout_request_id=str(body["CheckoutRequestID"]),
            merchant_request_id=str(body.get("MerchantRequestID", "")),
        )

    def query(self, account: MpesaAccount, checkout_request_id: str) -> PromptResult | None:
        timestamp = self._timestamp()
        res = self._post(
            account,
            "/mpesa/stkpushquery/v1/query",
            {
                "BusinessShortCode": account.shortcode,
                "Password": self._password(account, timestamp),
                "Timestamp": timestamp,
                "CheckoutRequestID": checkout_request_id,
            },
        )
        body = _json(res)
        if body.get("errorCode") == STILL_PROCESSING:
            return None
        if res.status_code != 200 or "ResultCode" not in body:
            logger.warning("Daraja status query failed: HTTP %s %s", res.status_code, res.text[:300])
            return None  # ask again later
        code = str(body["ResultCode"])
        # The query doesn't return the M-Pesa code; the callback, if it comes, fills it in.
        return PromptResult(
            checkout_request_id=checkout_request_id,
            paid=code == "0",
            result_code=code,
            description=result_message(code, str(body.get("ResultDesc", ""))),
        )

    def parse_callback(self, payload: Any) -> PromptResult:
        try:
            cb = payload["Body"]["stkCallback"]
            code = str(cb["ResultCode"])
            checkout = str(cb["CheckoutRequestID"])
        except (KeyError, TypeError) as exc:
            raise GatewayError("Not an STK Push callback.") from exc
        items = {item.get("Name"): item.get("Value") for item in (cb.get("CallbackMetadata") or {}).get("Item", [])}
        paid_at = None
        if items.get("TransactionDate"):
            try:
                paid_at = datetime.strptime(str(items["TransactionDate"]), "%Y%m%d%H%M%S").replace(tzinfo=NAIROBI)
            except ValueError:
                paid_at = None
        amount = items.get("Amount")
        return PromptResult(
            checkout_request_id=checkout,
            paid=code == "0",
            result_code=code,
            description=result_message(code, str(cb.get("ResultDesc", ""))),
            receipt=str(items.get("MpesaReceiptNumber") or ""),
            amount_kes=int(float(amount)) if amount is not None else None,
            phone=f"+{items['PhoneNumber']}" if items.get("PhoneNumber") else "",
            paid_at=paid_at,
        )


def _json(res: httpx.Response) -> dict[str, Any]:
    try:
        body = res.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


# --- Fake ----------------------------------------------------------------------------------


class FakeMpesaGateway(MpesaGateway):
    """Stands in for M-Pesa locally and in e2e: no network, predictable answers.

    A prompt counts as answered `ANSWER_AFTER` after it was sent: approved, or declined
    when the phone number ends in 000. What it needs is kept in the checkout id, so any
    API process can answer. Callbacks use Daraja's format.
    """

    ANSWER_AFTER = timedelta(seconds=4)
    PREFIX = "ws_CO_FAKE"

    def send_prompt(
        self,
        account: MpesaAccount,
        *,
        phone: str,
        amount_kes: int,
        reference: str,
        description: str,
        callback_url: str,
    ) -> PromptSent:
        outcome = "N" if phone.endswith("000") else "Y"
        checkout = f"{self.PREFIX}_{int(timezone.now().timestamp())}_{outcome}_{secrets.token_hex(6)}"
        logger.info("Fake M-Pesa prompt %s: KES %s to %s", checkout, amount_kes, phone)
        return PromptSent(checkout_request_id=checkout, merchant_request_id=f"fake-{secrets.token_hex(4)}")

    def query(self, account: MpesaAccount, checkout_request_id: str) -> PromptResult | None:
        try:
            _, _, _, sent, outcome, _ = checkout_request_id.split("_")
            sent_at = datetime.fromtimestamp(int(sent), tz=NAIROBI)
        except ValueError:
            return PromptResult(checkout_request_id, False, "1037", result_message("1037"))
        if timezone.now() - sent_at < self.ANSWER_AFTER:
            return None
        if outcome != "Y":
            return PromptResult(checkout_request_id, False, "1032", result_message("1032"))
        return PromptResult(
            checkout_request_id,
            True,
            "0",
            result_message("0"),
            receipt="T" + secrets.token_hex(5).upper()[:9],
            paid_at=timezone.now(),
        )

    def parse_callback(self, payload: Any) -> PromptResult:
        return DarajaGateway().parse_callback(payload)


GATEWAYS: dict[str, type[MpesaGateway]] = {"daraja": DarajaGateway, "fake": FakeMpesaGateway}


def get_gateway() -> MpesaGateway:
    try:
        return GATEWAYS[settings.MPESA_GATEWAY]()
    except KeyError as exc:
        raise GatewayError(f"Unknown MPESA_GATEWAY {settings.MPESA_GATEWAY!r}; use one of {sorted(GATEWAYS)}") from exc
