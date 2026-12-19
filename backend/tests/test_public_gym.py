from .factories import GymFactory, GymMembershipFactory


def test_public_profile_needs_no_login(client, db):
    GymFactory(
        slug="ironworks",
        name="Ironworks Gym",
        address="Ngong Road, Nairobi",
        opening_hours="Mon – Sat 5 am – 10 pm\n\nSun 7 am – 2 pm\n",
    )
    res = client.get("/api/v1/public/gyms/ironworks/")
    assert res.status_code == 200
    body = res.json()
    assert body["name"] == "Ironworks Gym"
    assert body["opening_hours"] == ["Mon – Sat 5 am – 10 pm", "Sun 7 am – 2 pm"]


def test_public_profile_exposes_no_people(client, db):
    gym = GymFactory(slug="ironworks")
    GymMembershipFactory(gym=gym)
    body = client.get("/api/v1/public/gyms/ironworks/").json()
    assert set(body) == {
        "slug",
        "name",
        "tagline",
        "address",
        "phone",
        "opening_hours",
        "timezone",
        "student_age_limit",
        "visit_days",
    }


def test_inactive_or_unknown_gym_is_404(client, db):
    GymFactory(slug="closed", is_active=False)
    assert client.get("/api/v1/public/gyms/closed/").status_code == 404
    res = client.get("/api/v1/public/gyms/nope/")
    assert res.status_code == 404
    assert res["Content-Type"] == "application/problem+json"


def test_invalid_token_does_not_break_public_page(client, db):
    GymFactory(slug="ironworks")
    res = client.get("/api/v1/public/gyms/ironworks/", HTTP_AUTHORIZATION="Bearer expired-or-garbage")
    assert res.status_code == 200
