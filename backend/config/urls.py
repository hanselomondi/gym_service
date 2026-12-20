from django.contrib import admin
from django.urls import URLPattern, URLResolver, include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularRedocView

from apps.core.api.docs import DocsView, docs_sign_in_return
from apps.core.views import healthz
from apps.payments.api import (
    MpesaCallbackView,
    MyPaymentCheckView,
    MyPaymentPromptView,
    MyPaymentQuoteView,
    MyPaymentsView,
)
from apps.reports.api import DashboardView
from apps.scheduling.api import PublicTimetableView
from apps.subscriptions.api import MySubscriptionView, PublicPlansView
from apps.tenancy.public_api import AcceptInvitationView, PublicGymView, PublicInvitationView
from apps.visits.api import PublicVisitRequestView

from .api_router import router

api_v1: list[URLPattern | URLResolver] = [
    path("", include("apps.accounts.urls")),
    path("public/gyms/<slug:slug>/", PublicGymView.as_view(), name="public-gym"),
    path("public/gyms/<slug:slug>/plans/", PublicPlansView.as_view(), name="public-gym-plans"),
    path(
        "public/gyms/<slug:slug>/visit-requests/",
        PublicVisitRequestView.as_view(),
        name="public-gym-visit-requests",
    ),
    path("public/gyms/<slug:slug>/timetable/", PublicTimetableView.as_view(), name="public-gym-timetable"),
    path("my/subscription/", MySubscriptionView.as_view(), name="my-subscription"),
    path("my/payments/", MyPaymentsView.as_view(), name="my-payments"),
    path("my/payments/quote/", MyPaymentQuoteView.as_view(), name="my-payment-quote"),
    path("my/payments/mpesa-prompt/", MyPaymentPromptView.as_view(), name="my-payment-prompt"),
    path("my/payments/<uuid:pk>/check/", MyPaymentCheckView.as_view(), name="my-payment-check"),
    # Before the router, so "mpesa" isn't read as a payment id.
    path("payments/mpesa/callback/<str:token>/", MpesaCallbackView.as_view(), name="mpesa-callback"),
    path("public/invitations/<str:token>/", PublicInvitationView.as_view(), name="public-invitation"),
    path("public/invitations/<str:token>/accept/", AcceptInvitationView.as_view(), name="accept-invitation"),
    path("dashboard/", DashboardView.as_view(), name="dashboard"),
    path("", include(router.urls)),
    path("schema/", SpectacularAPIView.as_view(api_version="v1"), name="schema"),
    path("docs/", DocsView.as_view(url_name="schema"), name="swagger-ui"),
    # Where Keycloak sends the docs page's sign-in back to (Swagger UI's default address).
    path("docs/oauth2-redirect.html", docs_sign_in_return, name="swagger-oauth-redirect"),
    path("redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
]

urlpatterns = [
    path("healthz", healthz, name="healthz"),
    path("admin/", admin.site.urls),
    path("api/v1/", include(api_v1)),
]
