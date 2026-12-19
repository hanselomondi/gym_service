"""M-Pesa gateways when things go wrong: Daraja refusing or unreachable, odd answers, the fake."""

from __future__ import annotations

from datetime import timedelta

import httpx
import pytest
from django.utils import timezone

from apps.core import tenant_context
from apps.payments.gateways import DarajaGateway, FakeMpesaGateway, GatewayError, get_gateway

from .factories import MpesaAccountFactory

pytestmark = pytest.mark.django_db

TOKEN = httpx.Response(200, json={"access_token": "tok", "expires_in": "3599"})


@pytest.fixture
def account(gym_a):
    with tenant_context.use_gym(gym_a):
        yield MpesaAccountFactory(gym=gym_a)


def daraja(handler):
    return DarajaGateway(transport=httpx.MockTransport(handler))


def send(gateway, account):
    return gateway.send_prompt(
        account, phone="+254712345678", amount_kes=100, reference="P1", description="Gym", callback_url="https://a/"
    )


def unreachable(request):
    raise httpx.ConnectError("refused")


def test_daraja_unreachable_for_a_token(account):
    with pytest.raises(GatewayError, match="can't be reached"):
        send(daraja(unreachable), account)


def test_daraja_refusing_the_gyms_keys(account):
    with pytest.raises(GatewayError, match="refused by Safaricom"):
        send(daraja(lambda request: httpx.Response(400, text="bad keys")), account)


def test_daraja_unreachable_after_the_token(account):
    def handler(request):
        if request.url.path == "/oauth/v1/generate":
            return TOKEN
        raise httpx.ReadTimeout("slow")

    with pytest.raises(GatewayError, match="can't be reached"):
        send(daraja(handler), account)


def test_daraja_refusing_a_prompt_says_why(account):
    def handler(request):
        if request.url.path == "/oauth/v1/generate":
            return TOKEN
        return httpx.Response(400, json={"errorMessage": "Invalid PhoneNumber"})

    with pytest.raises(GatewayError, match="Invalid PhoneNumber"):
        send(daraja(handler), account)


def test_the_daraja_token_is_reused(account):
    calls = []

    def handler(request):
        calls.append(request.url.path)
        if request.url.path == "/oauth/v1/generate":
            return TOKEN
        return httpx.Response(200, json={"CheckoutRequestID": "ws_CO_1", "ResponseCode": "0"})

    gateway = daraja(handler)
    send(gateway, account)
    send(gateway, account)

    assert calls.count("/oauth/v1/generate") == 1


@pytest.mark.parametrize(
    "answer",
    [httpx.Response(503, text="<html>down</html>"), httpx.Response(200, json=["not", "an", "object"])],
    ids=["not-json", "not-an-object"],
)
def test_a_status_query_daraja_cant_answer_is_asked_again_later(account, answer):
    def handler(request):
        if request.url.path == "/oauth/v1/generate":
            return TOKEN
        return answer

    assert daraja(handler).query(account, "ws_CO_1") is None


def test_a_callback_with_an_odd_date_still_counts():
    payload = {
        "Body": {
            "stkCallback": {
                "CheckoutRequestID": "ws_CO_1",
                "ResultCode": 0,
                "CallbackMetadata": {"Item": [{"Name": "TransactionDate", "Value": "yesterday"}]},
            }
        }
    }

    result = DarajaGateway().parse_callback(payload)

    assert result.paid
    assert result.paid_at is None
    assert (result.receipt, result.amount_kes, result.phone) == ("", None, "")


def test_unknown_result_codes_get_a_general_message():
    payload = {"Body": {"stkCallback": {"CheckoutRequestID": "ws_CO_1", "ResultCode": 9999}}}

    assert DarajaGateway().parse_callback(payload).description == "M-Pesa declined the payment (code 9999)."


def test_the_fake_gateway_fails_checkouts_it_didnt_send(account):
    result = FakeMpesaGateway().query(account, "ws_CO_not_from_the_fake")

    assert (result.paid, result.result_code) == (False, "1037")


def test_the_fake_gateway_approves_after_a_while(account, monkeypatch):
    gateway = FakeMpesaGateway()
    sent = gateway.send_prompt(
        account, phone="+254712345678", amount_kes=100, reference="P1", description="Gym", callback_url="https://a/"
    )
    assert gateway.query(account, sent.checkout_request_id) is None

    later = timezone.now() + timedelta(seconds=10)
    monkeypatch.setattr(timezone, "now", lambda: later)
    assert gateway.query(account, sent.checkout_request_id).paid


def test_the_gateway_comes_from_settings(settings):
    settings.MPESA_GATEWAY = "fake"
    assert isinstance(get_gateway(), FakeMpesaGateway)
    settings.MPESA_GATEWAY = "carrier-pigeon"
    with pytest.raises(GatewayError, match="Unknown MPESA_GATEWAY 'carrier-pigeon'"):
        get_gateway()
