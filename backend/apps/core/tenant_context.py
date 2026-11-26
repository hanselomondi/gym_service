"""The current tenant (gym) for the running request or job.

Stored in a ContextVar so it is safe with threads and async code. The tenant
middleware sets it per request; jobs set it explicitly with `use_gym()`.

States:
* a Gym instance: queries on tenant-scoped models are filtered to that gym;
* ALL_TENANTS: explicit platform-wide access (Django admin, platform jobs);
* unset: tenant-scoped queries raise `TenantContextMissing`. Failing loudly is
  deliberate: a forgotten tenant must never mean "every tenant".
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from apps.tenancy.models import Gym


class _AllTenants:
    def __repr__(self) -> str:
        return "ALL_TENANTS"


ALL_TENANTS: Final = _AllTenants()

_current: ContextVar[Gym | _AllTenants | None] = ContextVar("current_gym", default=None)


class TenantContextMissing(RuntimeError):
    """A tenant-scoped model was queried with no tenant in context."""


def get_current() -> Gym | _AllTenants | None:
    return _current.get()


def get_current_gym() -> Gym | None:
    value = _current.get()
    return None if value is None or value is ALL_TENANTS else value  # type: ignore[return-value]


@contextmanager
def use_gym(gym: Gym | _AllTenants | None) -> Iterator[None]:
    token = _current.set(gym)
    try:
        yield
    finally:
        _current.reset(token)


@contextmanager
def all_tenants() -> Iterator[None]:
    with use_gym(ALL_TENANTS):
        yield
