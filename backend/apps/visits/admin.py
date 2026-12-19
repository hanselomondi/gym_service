from django.contrib import admin

from apps.subscriptions.admin import ReadOnlyTenantAdmin

from .models import VisitRequest


@admin.register(VisitRequest)
class VisitRequestAdmin(ReadOnlyTenantAdmin):
    list_display = ("name", "gym", "phone_number", "preferred_day", "part_of_day", "state", "visit_at", "created_at")
    list_filter = ("gym", "state")
    search_fields = ("name", "phone_number")
