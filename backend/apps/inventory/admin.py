from django.contrib import admin

from apps.subscriptions.admin import ReadOnlyTenantAdmin

from .models import Equipment, Repair, StockItem, StockMovement


@admin.register(Equipment)
class EquipmentAdmin(ReadOnlyTenantAdmin):
    list_display = ("name", "gym", "area", "serial", "state")
    list_filter = ("gym", "state", "area")
    search_fields = ("name", "serial")


@admin.register(Repair)
class RepairAdmin(ReadOnlyTenantAdmin):
    list_display = ("equipment", "gym", "problem", "created_at", "closed_at", "cost_kes")
    list_filter = ("gym",)


@admin.register(StockItem)
class StockItemAdmin(ReadOnlyTenantAdmin):
    list_display = ("name", "gym", "on_hand", "reorder_level", "unit", "is_active")
    list_filter = ("gym", "is_active")
    search_fields = ("name",)


@admin.register(StockMovement)
class StockMovementAdmin(ReadOnlyTenantAdmin):
    list_display = ("item", "gym", "kind", "change", "on_hand_after", "cost_kes", "created_at")
    list_filter = ("gym", "kind")
