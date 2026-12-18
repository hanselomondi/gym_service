"""Phone numbers, the Keycloak admin client and the SMS senders, against fake HTTP."""

import json

import httpx
import pytest

from apps.accounts.identity import IdentityProviderError, KeycloakAdminClient, NewLogin, PasswordRejected
from apps.accounts.phone import InvalidPhoneNumber, normalise_phone, phone_username
from apps.messaging.backends import AfricasTalkingSmsBackend, SmsError

# --- Phone numbers ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw",
    ["0712345678", "0712 345 678", "+254712345678", "254712345678", "+254 712-345-678", "712345678", "00254712345678"],
)
def test_kenyan_numbers_are_stored_in_one_form(raw):
    assert normalise_phone(raw) == "+254712345678"


def test_safaricom_01_numbers_and_foreign_numbers():
    assert normalise_phone("0110 123 456") == "+254110123456"
    assert normalise_phone("+44 7700 900123") == "+447700900123"


@pytest.mark.parametrize("raw", ["", "12345", "07123", "0812345678", "+2547123456789", "07I2345678"])
def test_invalid_numbers_are_refused(raw):
    with pytest.raises(InvalidPhoneNumber):
        normalise_phone(raw)


def test_phone_username_is_digits_only():
    assert phone_username("+254712345678") == "254712345678"


# --- Keycloak admin client -------------------------------------------------------------


@pytest.fixture
def keycloak(settings):
    settings.KEYCLOAK_URL = "http://kc.test"
    settings.KEYCLOAK_REALM = "gym-dev"
    settings.KEYCLOAK_ADMIN_CLIENT_ID = "gym-backend"
    settings.KEYCLOAK_ADMIN_CLIENT_SECRET = "secret"
    KeycloakAdminClient._tokens.clear()
    calls = []
    responses = {}

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if request.url.path.endswith("/openid-connect/token"):
            return httpx.Response(200, json={"access_token": "svc-token", "expires_in": 300})
        key = (request.method, request.url.path)
        return responses.get(key, httpx.Response(404, json={"error": "not found"}))

    def client():
        return KeycloakAdminClient(transport=httpx.MockTransport(handler))

    yield client, calls, responses
    KeycloakAdminClient._tokens.clear()


def test_create_user_returns_the_new_id(keycloak):
    client, calls, responses = keycloak
    responses[("POST", "/admin/realms/gym-dev/users")] = httpx.Response(
        201, headers={"Location": "http://kc.test/admin/realms/gym-dev/users/abc-123"}
    )

    subject = client().create_user(NewLogin("254712345678", "Wanjiru", "Njoroge"))

    assert subject == "abc-123"
    create = calls[-1]
    assert create.headers["Authorization"] == "Bearer svc-token"
    assert json.loads(create.content) == {
        "username": "254712345678",
        "firstName": "Wanjiru",
        "lastName": "Njoroge",
        "enabled": True,
    }


def test_create_user_reuses_an_existing_login(keycloak):
    client, _, responses = keycloak
    responses[("POST", "/admin/realms/gym-dev/users")] = httpx.Response(409, json={"errorMessage": "exists"})
    responses[("GET", "/admin/realms/gym-dev/users")] = httpx.Response(200, json=[{"id": "existing-1"}])

    assert client().create_user(NewLogin("w@example.com", "W", "N", "w@example.com")) == "existing-1"


def test_weak_password_raises_with_keycloaks_reason(keycloak):
    client, _, responses = keycloak
    keycloak_says = {
        "error": "invalidPasswordMinLengthMessage",
        "error_description": "Invalid password: minimum length 10.",
    }
    responses[("PUT", "/admin/realms/gym-dev/users/abc/reset-password")] = httpx.Response(400, json=keycloak_says)

    with pytest.raises(PasswordRejected, match="minimum length 10"):
        client().set_password("abc", "short")


def test_service_token_is_reused_between_calls(keycloak):
    client, calls, responses = keycloak
    responses[("PUT", "/admin/realms/gym-dev/users/abc/reset-password")] = httpx.Response(204)

    client().set_password("abc", "long-enough-1")
    client().set_password("abc", "long-enough-2")

    assert sum(c.url.path.endswith("/token") for c in calls) == 1


def test_unreachable_keycloak_is_an_identity_error(settings):
    settings.KEYCLOAK_URL = "http://kc.test"
    KeycloakAdminClient._tokens.clear()

    def down(request):
        raise httpx.ConnectError("refused")

    with pytest.raises(IdentityProviderError):
        KeycloakAdminClient(transport=httpx.MockTransport(down)).create_user(NewLogin("u", "A", "B"))


# --- Africa's Talking ------------------------------------------------------------------


def _at(settings, handler, username="sandbox"):
    settings.AFRICASTALKING_USERNAME = username
    settings.AFRICASTALKING_API_KEY = "key"
    settings.AFRICASTALKING_SENDER_ID = ""
    return AfricasTalkingSmsBackend(transport=httpx.MockTransport(handler))


def test_africastalking_sandbox_send(settings):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(
            201, json={"SMSMessageData": {"Recipients": [{"status": "Success", "messageId": "ATX-1"}]}}
        )

    assert _at(settings, handler).send("+254712345678", "Hello") == "ATX-1"
    assert seen[0].url.host == "api.sandbox.africastalking.com"
    assert seen[0].headers["apiKey"] == "key"
    assert b"to=%2B254712345678" in seen[0].content


def test_africastalking_live_host_and_rejection(settings):
    def handler(request):
        assert request.url.host == "api.africastalking.com"
        return httpx.Response(201, json={"SMSMessageData": {"Recipients": [{"status": "InsufficientBalance"}]}})

    with pytest.raises(SmsError, match="InsufficientBalance"):
        _at(settings, handler, username="gymplatform").send("+254712345678", "Hello")
