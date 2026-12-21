from django.contrib import admin

from apps.subscriptions.admin import ReadOnlyTenantAdmin

from .models import Event, EventRegistration


@admin.register(Event)
class EventAdmin(ReadOnlyTenantAdmin):
    list_display = ("title", "gym", "starts_at", "ends_at", "price_kes", "capacity", "state")
    list_filter = ("gym", "state")
    search_fields = ("title",)
    date_hierarchy = "starts_at"


@admin.register(EventRegistration)
class EventRegistrationAdmin(ReadOnlyTenantAdmin):
    list_display = ("__str__", "gym", "event", "state", "price_kes", "created_at")
    list_filter = ("gym", "state")
