from django.contrib import admin

from apps.subscriptions.admin import ReadOnlyTenantAdmin

from .models import ClassType, ScheduleItem, Series


@admin.register(ClassType)
class ClassTypeAdmin(ReadOnlyTenantAdmin):
    list_display = ("name", "gym", "minutes", "state")
    list_filter = ("gym", "state")
    search_fields = ("name",)


@admin.register(Series)
class SeriesAdmin(ReadOnlyTenantAdmin):
    list_display = ("__str__", "gym", "kind", "weekday", "start_time", "starts_on", "ends_on")
    list_filter = ("gym", "kind")


@admin.register(ScheduleItem)
class ScheduleItemAdmin(ReadOnlyTenantAdmin):
    list_display = ("__str__", "gym", "kind", "starts_at", "state")
    list_filter = ("gym", "kind", "state")
    date_hierarchy = "starts_at"
