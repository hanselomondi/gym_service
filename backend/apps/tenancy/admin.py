from django.contrib import admin
from simple_history.admin import SimpleHistoryAdmin

from .models import Gym, GymMembership, Invitation


@admin.register(Gym)
class GymAdmin(SimpleHistoryAdmin):
    list_display = ("name", "slug", "custom_domain", "is_active", "created_at")
    search_fields = ("name", "slug", "custom_domain")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(GymMembership)
class GymMembershipAdmin(SimpleHistoryAdmin):
    """Platform-admin view. The admin runs with platform-wide tenant access."""

    list_display = ("user", "gym", "role", "state", "created_at")
    list_filter = ("gym", "role", "state")
    search_fields = ("user__username", "user__email")
    readonly_fields = ("state",)
    fields = ("gym", "user", "role", "state")

    def get_queryset(self, request):
        return GymMembership.all_tenants.select_related("user", "gym")

    def get_readonly_fields(self, request, obj=None):
        return ("gym", "state") if obj else ("state",)


@admin.register(Invitation)
class InvitationAdmin(SimpleHistoryAdmin):
    """Set-password links, read-only. Only the token's hash is stored, so links can't be recovered here."""

    list_display = ("membership", "gym", "channel", "recipient", "state", "expires_at", "created_at")
    list_filter = ("gym", "channel", "state")
    search_fields = ("recipient", "membership__user__username")
    exclude = ("token_hash",)

    def get_queryset(self, request):
        return Invitation.all_tenants.select_related("gym", "membership__user")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
