from django.contrib import admin

from .models import StateTransition


@admin.register(StateTransition)
class StateTransitionAdmin(admin.ModelAdmin):
    list_display = ("created_at", "content_type", "object_id", "transition", "source", "target", "actor")
    list_filter = ("content_type", "transition")
    search_fields = ("object_id",)
    readonly_fields = [f.name for f in StateTransition._meta.fields]

    def has_add_permission(self, request):  # audit rows are append-only
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
