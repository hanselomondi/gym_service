from django import forms
from django.contrib import admin
from simple_history.admin import SimpleHistoryAdmin

from apps.subscriptions.admin import ReadOnlyTenantAdmin

from .models import MpesaAccount, Payment


class MpesaAccountForm(forms.ModelForm):
    """Keys are write-only: the form never shows them, and leaving one empty keeps it."""

    SECRETS = ("consumer_key", "consumer_secret", "passkey")

    consumer_key = forms.CharField(required=False, widget=forms.PasswordInput(render_value=False))
    consumer_secret = forms.CharField(required=False, widget=forms.PasswordInput(render_value=False))
    passkey = forms.CharField(required=False, widget=forms.PasswordInput(render_value=False))

    class Meta:
        model = MpesaAccount
        fields = ("gym", "shortcode_type", "shortcode", "till_number", "environment", "is_enabled")

    def clean(self):
        data = super().clean() or {}
        for name in self.SECRETS:
            if data.get(name):
                continue
            if not (self.instance.pk and getattr(self.instance, name)):
                self.add_error(name, "Required.")
            # Left empty: keep the saved key. (The admin passes these fields to the model
            # form, which would otherwise copy the empty value onto the account.)
            data.pop(name, None)
        return data

    def save(self, commit=True):
        account = super().save(commit=False)
        for name in self.SECRETS:
            if self.cleaned_data.get(name):
                setattr(account, name, self.cleaned_data[name])
        if commit:
            account.save()
        return account


@admin.register(MpesaAccount)
class MpesaAccountAdmin(SimpleHistoryAdmin):
    """Platform operators set up each gym's M-Pesa here until gyms have a Settings screen."""

    form = MpesaAccountForm
    list_display = ("gym", "shortcode_type", "shortcode", "environment", "is_enabled")
    list_filter = ("environment", "is_enabled")

    def get_queryset(self, request):
        return MpesaAccount.all_tenants.select_related("gym")


@admin.register(Payment)
class PaymentAdmin(ReadOnlyTenantAdmin):
    list_display = ("reference", "gym", "amount_kes", "method", "state", "mpesa_receipt", "paid_at")
    list_filter = ("gym", "method", "state")
    search_fields = ("reference", "mpesa_receipt", "subscription__holder__last_name")
