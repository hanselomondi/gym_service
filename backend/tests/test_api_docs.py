"""The API docs page: served from our own static files, with sign-in when a client is set."""

import pytest
from drf_spectacular.settings import spectacular_settings
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _plain_static_files(settings):
    """Pages link to static files; tests don't run collectstatic, so skip the hashed manifest."""
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }


def served_schema(client: APIClient) -> dict:
    res = client.get("/api/v1/schema/", {"format": "json"})
    assert res.status_code == 200
    return res.json()


def test_the_docs_page_can_sign_in_when_a_client_is_set(settings):
    settings.API_DOCS_OIDC_CLIENT_ID = "gym-api-docs"
    settings.OIDC_ISSUER = "http://auth.localhost/realms/gym-dev"

    schema = served_schema(APIClient())

    assert schema["components"]["securitySchemes"]["docsSignIn"] == {
        "type": "oauth2",
        "flows": {
            "authorizationCode": {
                "authorizationUrl": "http://auth.localhost/realms/gym-dev/protocol/openid-connect/auth",
                "tokenUrl": "http://auth.localhost/realms/gym-dev/protocol/openid-connect/token",
                "scopes": {"openid": "Sign in"},
            }
        },
        "description": (
            "Sign in with a demo user on this page (local and dev only). Requests then send "
            "the access token as a bearer token."
        ),
    }
    me = schema["paths"]["/api/v1/me/"]["get"]
    assert me["security"] == [{"oidcBearer": []}, {"docsSignIn": []}]
    # Public endpoints stay public.
    plans = schema["paths"]["/api/v1/public/gyms/{slug}/plans/"]["get"]
    assert {"docsSignIn": []} not in plans.get("security", [])


def test_without_a_client_the_docs_only_take_a_pasted_token(settings):
    settings.API_DOCS_OIDC_CLIENT_ID = ""

    schema = served_schema(APIClient())

    assert "docsSignIn" not in schema["components"]["securitySchemes"]
    assert schema["paths"]["/api/v1/me/"]["get"]["security"] == [{"oidcBearer": []}]


def test_the_docs_page_starts_the_sign_in_with_pkce(monkeypatch):
    config = {"clientId": "gym-api-docs", "usePkceWithAuthorizationCodeGrant": True}
    monkeypatch.setattr(spectacular_settings, "SWAGGER_UI_OAUTH2_CONFIG", config)

    res = APIClient().get("/api/v1/docs/")
    page = res.content.decode()

    assert "/static/drf_spectacular_sidecar/swagger-ui-dist/" in page  # not from a CDN
    assert 'ui.initOAuth({\n  "clientId": "gym-api-docs",\n  "usePkceWithAuthorizationCodeGrant": true\n})' in page
    # The sign-in popup leaves our origin; the page must keep its link to it.
    assert res["Cross-Origin-Opener-Policy"] == "same-origin-allow-popups"


def test_the_sign_in_returns_to_a_page_that_hands_the_code_back():
    res = APIClient().get("/api/v1/docs/oauth2-redirect.html", {"state": "abc", "code": "xyz"})

    assert res.status_code == 200
    assert '<script src="/static/drf_spectacular_sidecar/swagger-ui-dist/oauth2-redirect.js">' in res.content.decode()
    assert res["Cross-Origin-Opener-Policy"] == "unsafe-none"


def test_other_pages_keep_the_strict_opener_policy():
    assert APIClient().get("/api/v1/redoc/")["Cross-Origin-Opener-Policy"] == "same-origin"
