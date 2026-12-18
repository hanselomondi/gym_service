from django.contrib import admin

from .models import OutboundMessage


@admin.register(OutboundMessage)
class OutboundMessageAdmin(admin.ModelAdmin):
    """Platform-admin view of every message, read-only."""

    list_display = ("created_at", "gym", "channel", "kind", "recipient", "state")
    list_filter = ("gym", "channel", "kind", "state")
    search_fields = ("recipient", "body")

    def get_queryset(self, request):
        return OutboundMessage.all_tenants.select_related("gym")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
