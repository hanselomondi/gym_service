from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "email", "first_name", "last_name", "idp_subject", "is_staff")
    search_fields = ("username", "email", "first_name", "last_name", "idp_subject")
    fieldsets = (*(BaseUserAdmin.fieldsets or ()), ("Identity provider", {"fields": ("idp_subject", "phone_number")}))
