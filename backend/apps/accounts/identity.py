"""Creating logins and setting passwords in the identity provider (Keycloak).

The API signs in to Keycloak as its own service account (client credentials, client
`gym-backend`, roles `manage-users`, `view-users`, `query-users`) and calls the Admin
REST API. Code depends on the `IdentityProvider` protocol and gets an implementation
from `get_identity_provider()`, chosen by the `IDENTITY_PROVIDER` setting; tests use
`FakeIdentityProvider`.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any, ClassVar, Protocol

import httpx
from django.conf import settings
from django.utils.module_loading import import_string


class IdentityProviderError(Exception):
    """The identity provider could not be reached or refused the request."""


class PasswordRejected(IdentityProviderError):
    """The password does not meet the realm's password policy. The message says why."""


@dataclass(frozen=True)
class NewLogin:
    username: str
    first_name: str
    last_name: str
    email: str = ""


class IdentityProvider(Protocol):
    def create_user(self, login: NewLogin) -> str:
        """Create a login without a password and return its subject (the token's `sub`).

        If the username already exists, return that user's subject instead.
        """
        ...

    def set_password(self, subject: str, password: str) -> None: ...


class KeycloakAdminClient:
    """Keycloak Admin REST API, as the `gym-backend` service account."""

    _tokens: ClassVar[dict[tuple[str, str], tuple[str, float]]] = {}
    _lock = threading.Lock()

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self.base_url = settings.KEYCLOAK_URL.rstrip("/")
        self.realm = settings.KEYCLOAK_REALM
        self.client_id = settings.KEYCLOAK_ADMIN_CLIENT_ID
        self.client_secret = settings.KEYCLOAK_ADMIN_CLIENT_SECRET
        self._http = httpx.Client(base_url=self.base_url, timeout=10, transport=transport)

    # --- IdentityProvider ---------------------------------------------------------------

    def create_user(self, login: NewLogin) -> str:
        body: dict[str, Any] = {
            "username": login.username,
            "firstName": login.first_name,
            "lastName": login.last_name,
            "enabled": True,
        }
        if login.email:
            body["email"] = login.email
        res = self._request("POST", "/users", json=body)
        if res.status_code == 201:
            return res.headers["Location"].rstrip("/").rsplit("/", 1)[-1]
        if res.status_code == 409:  # created earlier, e.g. by a request that failed later
            existing = self._find_user(login.username)
            if existing:
                return existing
        raise IdentityProviderError(f"Keycloak refused to create {login.username!r}: {self._message(res)}")

    def set_password(self, subject: str, password: str) -> None:
        res = self._request(
            "PUT", f"/users/{subject}/reset-password", json={"type": "password", "value": password, "temporary": False}
        )
        if res.status_code == 400:
            raise PasswordRejected(self._message(res))
        if res.status_code != 204:
            raise IdentityProviderError(f"Keycloak refused to set the password: {self._message(res)}")

    # --- internals ----------------------------------------------------------------------

    def _find_user(self, username: str) -> str | None:
        res = self._request("GET", "/users", params={"username": username, "exact": "true"})
        users = res.json() if res.status_code == 200 else []
        return users[0]["id"] if users else None

    def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        url = f"/admin/realms/{self.realm}{path}"
        try:
            res = self._http.request(method, url, headers=self._auth(), **kwargs)
            if res.status_code == 401:  # token revoked or expired early: get a new one once
                res = self._http.request(method, url, headers=self._auth(refresh=True), **kwargs)
        except httpx.HTTPError as exc:
            raise IdentityProviderError(f"Keycloak is unreachable: {exc}") from exc
        return res

    def _auth(self, refresh: bool = False) -> dict[str, str]:
        key = (self.base_url, self.client_id)
        with self._lock:
            cached = self._tokens.get(key)
            if refresh or cached is None or cached[1] <= time.monotonic():
                res = self._http.post(
                    f"/realms/{self.realm}/protocol/openid-connect/token",
                    data={
                        "grant_type": "client_credentials",
                        "client_id": self.client_id,
                        "client_secret": self.client_secret,
                    },
                )
                if res.status_code != 200:
                    raise IdentityProviderError(f"Keycloak refused the service account: {self._message(res)}")
                data = res.json()
                cached = (data["access_token"], time.monotonic() + data.get("expires_in", 60) - 30)
                self._tokens[key] = cached
        return {"Authorization": f"Bearer {cached[0]}"}

    @staticmethod
    def _message(res: httpx.Response) -> str:
        try:
            data = res.json()
        except ValueError:
            return f"HTTP {res.status_code}"
        return data.get("error_description") or data.get("errorMessage") or data.get("error") or str(data)


class FakeIdentityProvider:
    """In-memory stand-in for tests. Applies the realm's minimum password length."""

    users: ClassVar[dict[str, dict[str, Any]]] = {}

    def create_user(self, login: NewLogin) -> str:
        for subject, user in self.users.items():
            if user["username"] == login.username:
                return subject
        subject = f"fake-{len(self.users) + 1}"
        self.users[subject] = {"username": login.username, "login": login, "password": None}
        return subject

    def set_password(self, subject: str, password: str) -> None:
        if len(password) < 10:
            raise PasswordRejected("Invalid password: minimum length 10.")
        if password == self.users[subject]["username"]:
            raise PasswordRejected("Invalid password: must not be equal to the username.")
        self.users[subject]["password"] = password

    @classmethod
    def reset(cls) -> None:
        cls.users = {}


def get_identity_provider() -> IdentityProvider:
    return import_string(settings.IDENTITY_PROVIDER)()
