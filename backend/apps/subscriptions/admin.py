from django.contrib import admin
from simple_history.admin import SimpleHistoryAdmin

from .models import Dependant, Eligibility, Plan, Subscription, SubscriptionPeriod


class ReadOnlyTenantAdmin(SimpleHistoryAdmin):
    """Platform-admin views, read-only: gyms change these through the app, where the rules live."""

    def get_queryset(self, request):
        return self.model.all_tenants.select_related("gym")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Plan)
class PlanAdmin(ReadOnlyTenantAdmin):
    list_display = ("name", "gym", "category", "price_kes", "duration_count", "duration_unit", "max_seats", "state")
    list_filter = ("gym", "category", "state")
    search_fields = ("name",)


@admin.register(Subscription)
class SubscriptionAdmin(ReadOnlyTenantAdmin):
    list_display = ("holder", "gym", "plan", "state", "ends_on")
    list_filter = ("gym", "state")
    search_fields = ("holder__username", "holder__first_name", "holder__last_name")


@admin.register(SubscriptionPeriod)
class SubscriptionPeriodAdmin(ReadOnlyTenantAdmin):
    list_display = ("subscription", "gym", "starts_on", "ends_on", "price_kes")
    list_filter = ("gym",)


@admin.register(Dependant)
class DependantAdmin(ReadOnlyTenantAdmin):
    list_display = ("first_name", "last_name", "subscription", "gym", "state")
    list_filter = ("gym", "state")


@admin.register(Eligibility)
class EligibilityAdmin(ReadOnlyTenantAdmin):
    list_display = ("user", "gym", "rule", "id_type", "id_last4", "valid_until", "state")
    list_filter = ("gym", "rule", "state")
