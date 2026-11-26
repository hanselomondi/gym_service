"""Single router for /api/v1.

Every tenant-scoped viewset registered here is automatically covered by the
cross-tenant isolation test suite (tests/test_tenant_isolation.py).
"""

from rest_framework.routers import DefaultRouter

from apps.tenancy.api import GymMembershipViewSet

router = DefaultRouter(trailing_slash=True)
router.include_root_view = False

router.register("memberships", GymMembershipViewSet, basename="gym-membership")
