import pytest

from apps.core.fsm import history
from apps.tenancy.models import GymMembership, Role

from .factories import GymMembershipFactory


def test_clients_cannot_list_members(gym_a, client_for):
    client_user = GymMembershipFactory(gym=gym_a, role=Role.CLIENT).user
    res = client_for(client_user, gym_a).get("/api/v1/memberships/")
    assert res.status_code == 403
    assert res.json()["type"].endswith("/forbidden")


def test_deactivated_admin_loses_access(gym_a, client_for):
    admin = GymMembershipFactory(gym=gym_a, role=Role.ADMIN, state=GymMembership.State.DEACTIVATED).user
    assert client_for(admin, gym_a).get("/api/v1/memberships/").status_code == 404


def test_state_cannot_be_assigned_directly(gym_a):
    m = GymMembershipFactory(gym=gym_a)
    with pytest.raises(AttributeError):
        m.state = GymMembership.State.DEACTIVATED


def test_state_is_read_only_in_api(gym_a, admin_a, client_for):
    m = GymMembershipFactory(gym=gym_a)
    res = client_for(admin_a, gym_a).patch(f"/api/v1/memberships/{m.pk}/", {"state": "deactivated", "role": "staff"})
    assert res.status_code == 200
    assert res.json()["state"] == "active"
    assert res.json()["role"] == "staff"


def test_available_transitions_listed_for_admin(gym_a, admin_a, client_for):
    m = GymMembershipFactory(gym=gym_a)
    res = client_for(admin_a, gym_a).get(f"/api/v1/memberships/{m.pk}/")
    assert res.json()["available_transitions"] == ["deactivate"]


def test_transition_runs_and_is_logged(gym_a, admin_a, client_for):
    m = GymMembershipFactory(gym=gym_a)
    res = client_for(admin_a, gym_a).post(
        f"/api/v1/memberships/{m.pk}/transitions/deactivate/", {"reason": "Left the gym"}
    )
    assert res.status_code == 200
    assert res.json()["state"] == "deactivated"
    assert res.json()["available_transitions"] == ["reactivate"]

    last = list(history(m))[-1]
    assert (last.transition, last.source, last.target) == ("deactivate", "active", "deactivated")
    assert last.actor == admin_a
    assert last.reason == "Left the gym"
    assert last.gym_id == gym_a.id

    res = client_for(admin_a, gym_a).post(f"/api/v1/memberships/{m.pk}/transitions/reactivate/", {"reason": "Back"})
    assert res.status_code == 200
    assert res.json()["state"] == "active"


def test_invalid_transition_is_409_problem(gym_a, admin_a, client_for):
    m = GymMembershipFactory(gym=gym_a)
    res = client_for(admin_a, gym_a).post(f"/api/v1/memberships/{m.pk}/transitions/reactivate/", {})
    assert res.status_code == 409
    body = res.json()
    assert body["type"].endswith("/invalid-transition")
    assert body["current_state"] == "active"


def test_unknown_transition_is_404(gym_a, admin_a, client_for):
    m = GymMembershipFactory(gym=gym_a)
    res = client_for(admin_a, gym_a).post(f"/api/v1/memberships/{m.pk}/transitions/explode/", {})
    assert res.status_code == 404


def test_validation_errors_use_problem_format(gym_a, admin_a, client_for):
    m = GymMembershipFactory(gym=gym_a)
    res = client_for(admin_a, gym_a).patch(f"/api/v1/memberships/{m.pk}/", {"role": "wizard"})
    assert res.status_code == 400
    body = res.json()
    assert body["type"].endswith("/validation-error")
    assert "role" in body["errors"]


def test_admin_cannot_deactivate_themselves(gym_a, admin_a, client_for):
    own = GymMembership.all_tenants.get(gym=gym_a, user=admin_a)
    client = client_for(admin_a, gym_a)
    assert client.get(f"/api/v1/memberships/{own.pk}/").json()["available_transitions"] == []
    assert client.post(f"/api/v1/memberships/{own.pk}/transitions/deactivate/", {}).status_code == 403
