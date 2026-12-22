from django.contrib import admin

from apps.subscriptions.admin import ReadOnlyTenantAdmin

from .models import Campaign, Notification


@admin.register(Campaign)
class CampaignAdmin(ReadOnlyTenantAdmin):
    list_display = ("title", "gym", "audience", "send_at", "state", "recipients", "sms_segments")
    list_filter = ("gym", "state", "audience")
    search_fields = ("title", "body")
    date_hierarchy = "send_at"


@admin.register(Notification)
class NotificationAdmin(ReadOnlyTenantAdmin):
    list_display = ("title", "gym", "user", "kind", "created_at", "read_at")
    list_filter = ("gym", "kind")
    search_fields = ("title",)
