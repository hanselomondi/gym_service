"""Single router for /api/v1.

Every tenant-scoped viewset registered here is automatically covered by the
cross-tenant isolation test suite (tests/test_tenant_isolation.py).
"""

from rest_framework.routers import DefaultRouter

from apps.events.api import EventRegistrationViewSet, EventViewSet
from apps.inventory.api import EquipmentViewSet, StockItemViewSet
from apps.notifications.api import CampaignViewSet
from apps.payments.api import PaymentViewSet
from apps.scheduling.api import ClassTypeViewSet, ScheduleItemViewSet
from apps.subscriptions.api import DependantViewSet, EligibilityViewSet, PlanViewSet, SubscriptionViewSet
from apps.tenancy.api import GymMembershipViewSet
from apps.visits.api import VisitRequestViewSet

router = DefaultRouter(trailing_slash=True)
router.include_root_view = False

router.register("memberships", GymMembershipViewSet, basename="gym-membership")
router.register("plans", PlanViewSet, basename="plan")
router.register("subscriptions", SubscriptionViewSet, basename="subscription")
router.register("dependants", DependantViewSet, basename="dependant")
router.register("eligibilities", EligibilityViewSet, basename="eligibility")
router.register("payments", PaymentViewSet, basename="payment")
router.register("visit-requests", VisitRequestViewSet, basename="visit-request")
router.register("class-types", ClassTypeViewSet, basename="class-type")
router.register("schedule", ScheduleItemViewSet, basename="schedule-item")
router.register("events", EventViewSet, basename="event")
router.register("event-registrations", EventRegistrationViewSet, basename="event-registration")
router.register("campaigns", CampaignViewSet, basename="campaign")
router.register("equipment", EquipmentViewSet, basename="equipment")
router.register("stock-items", StockItemViewSet, basename="stock-item")
