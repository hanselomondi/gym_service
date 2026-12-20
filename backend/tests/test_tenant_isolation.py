"""Cross-tenant isolation, generated for every tenant-scoped endpoint.

An admin of gym A must never see or change gym B's rows: list hides them,
and detail/update/delete/transition return 404 (not 403, so IDs don't leak).
"""

import pytest
from django.core.exceptions import ValidationError

from apps.core import tenant_context
from apps.core.api.viewsets import TenantViewSet
from apps.tenancy.models import GymMembership
from config.api_router import router

from .factories import TENANT_FACTORIES, GymFactory

TENANT_ROUTES = [(prefix, viewset) for prefix, viewset, _ in router.registry if issubclass(viewset, TenantViewSet)]


def test_every_tenant_viewset_has_a_factory():
    missing = [v.__name__ for _, v in TENANT_ROUTES if v.model not in TENANT_FACTORIES]
    assert not missing, f"Add these models to TENANT_FACTORIES: {missing}"


@pytest.mark.parametrize(("prefix", "viewset"), TENANT_ROUTES, ids=[p for p, _ in TENANT_ROUTES])
class TestCrossTenant:
    @pytest.fixture
    def foreign_obj(self, viewset, gym_b):
        return TENANT_FACTORIES[viewset.model](gym=gym_b)

    def test_list_hides_other_gyms(self, prefix, viewset, gym_a, admin_a, foreign_obj, client_for):
        query = {}
        if prefix == "schedule":  # needs a date range: the foreign item's day
            day = foreign_obj.occurs_on.isoformat()
            query = {"start": day, "end": day}
        res = client_for(admin_a, gym_a).get(f"/api/v1/{prefix}/", query)
        assert res.status_code == 200
        body = res.json()
        rows = body["results"] if isinstance(body, dict) else body
        assert str(foreign_obj.pk) not in {row["id"] for row in rows}

    @pytest.mark.parametrize("method", ["get", "patch", "put", "delete"])
    def test_detail_is_404(self, prefix, viewset, method, gym_a, admin_a, foreign_obj, client_for):
        res = getattr(client_for(admin_a, gym_a), method)(f"/api/v1/{prefix}/{foreign_obj.pk}/", {})
        assert res.status_code in (404, 405)

    def test_transition_is_404(self, prefix, viewset, gym_a, admin_a, foreign_obj, client_for):
        res = client_for(admin_a, gym_a).post(f"/api/v1/{prefix}/{foreign_obj.pk}/transitions/deactivate/", {})
        assert res.status_code == 404

    def test_naming_a_gym_you_dont_belong_to_is_404(self, prefix, viewset, gym_b, admin_a, client_for):
        res = client_for(admin_a, gym_b).get(f"/api/v1/{prefix}/")
        assert res.status_code == 404


def test_scoped_manager_refuses_to_run_without_a_tenant(db):
    with pytest.raises(tenant_context.TenantContextMissing):
        list(GymMembership.objects.all())


def test_scoped_manager_filters_to_current_gym(gym_a, gym_b):
    from .factories import GymMembershipFactory

    mine = GymMembershipFactory(gym=gym_a)
    GymMembershipFactory(gym=gym_b)
    with tenant_context.use_gym(gym_a):
        assert list(GymMembership.objects.all()) == [mine]


def test_unknown_gym_header_returns_problem_404(admin_a, client_for):
    res = client_for(admin_a).get("/api/v1/memberships/", HTTP_X_GYM="no-such-gym")
    assert res.status_code == 404
    assert res["Content-Type"] == "application/problem+json"
    assert res.json()["type"].endswith("/gym-not-found")


def test_tenant_endpoint_without_gym_is_400(admin_a, client_for):
    res = client_for(admin_a).get("/api/v1/memberships/")
    assert res.status_code == 400
    assert res.json()["type"].endswith("/gym-required")


def test_gym_resolved_from_subdomain(settings, gym_a, admin_a, client_for):
    settings.PLATFORM_BASE_DOMAIN = "gymplatform.test"
    settings.ALLOWED_HOSTS = [".gymplatform.test"]
    res = client_for(admin_a).get("/api/v1/memberships/", HTTP_HOST="ironworks.gymplatform.test")
    assert res.status_code == 200


@pytest.mark.parametrize("slug", ["api", "auth", "www", "app"])
def test_gym_slug_cannot_be_a_platform_subdomain(db, slug):
    with pytest.raises(ValidationError) as exc:
        GymFactory.build(slug=slug).full_clean()
    assert "slug" in exc.value.message_dict


def test_gym_site_is_a_subdomain_of_the_web_app(settings, gym_a):
    settings.APP_BASE_URL = "http://app.localhost:3000"
    assert gym_a.site_url("/enter") == f"http://{gym_a.slug}.app.localhost:3000/enter"


def test_gym_resolved_from_its_own_domain(settings, gym_a, admin_a, client_for):
    gym_a.custom_domain = "ironworks.co.ke"
    gym_a.save()
    settings.ALLOWED_HOSTS = ["ironworks.co.ke"]

    res = client_for(admin_a).get("/api/v1/memberships/", HTTP_HOST="ironworks.co.ke")

    assert res.status_code == 200


@pytest.mark.parametrize("host", ["api.gymplatform.test", "a.b.gymplatform.test", "gymplatform.test"])
def test_platform_hosts_name_no_gym(settings, admin_a, client_for, host):
    settings.PLATFORM_BASE_DOMAIN = "gymplatform.test"
    settings.ALLOWED_HOSTS = [".gymplatform.test", "gymplatform.test"]

    res = client_for(admin_a).get("/api/v1/memberships/", HTTP_HOST=host)

    assert res.status_code == 400
    assert res.json()["type"].endswith("/gym-required")


def test_ordinary_slugs_are_allowed(db):
    GymFactory.build(slug="ironworks-westlands").full_clean()
