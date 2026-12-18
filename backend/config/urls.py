from django.contrib import admin
from django.urls import URLPattern, URLResolver, include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularRedocView, SpectacularSwaggerView

from apps.core.views import healthz
from apps.subscriptions.api import MySubscriptionView, PublicPlansView
from apps.tenancy.public_api import AcceptInvitationView, PublicGymView, PublicInvitationView

from .api_router import router

api_v1: list[URLPattern | URLResolver] = [
    path("", include("apps.accounts.urls")),
    path("public/gyms/<slug:slug>/", PublicGymView.as_view(), name="public-gym"),
    path("public/gyms/<slug:slug>/plans/", PublicPlansView.as_view(), name="public-gym-plans"),
    path("my/subscription/", MySubscriptionView.as_view(), name="my-subscription"),
    path("public/invitations/<str:token>/", PublicInvitationView.as_view(), name="public-invitation"),
    path("public/invitations/<str:token>/accept/", AcceptInvitationView.as_view(), name="accept-invitation"),
    path("", include(router.urls)),
    path("schema/", SpectacularAPIView.as_view(api_version="v1"), name="schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
]

urlpatterns = [
    path("healthz", healthz, name="healthz"),
    path("admin/", admin.site.urls),
    path("api/v1/", include(api_v1)),
]
