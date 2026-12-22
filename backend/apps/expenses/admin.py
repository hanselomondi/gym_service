from django.contrib import admin

from apps.subscriptions.admin import ReadOnlyTenantAdmin

from .models import Expense


@admin.register(Expense)
class ExpenseAdmin(ReadOnlyTenantAdmin):
    list_display = ("description", "gym", "category", "amount_kes", "spent_on", "method", "source")
    list_filter = ("gym", "category", "source")
    search_fields = ("description",)
    date_hierarchy = "spent_on"
