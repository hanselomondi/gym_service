def test_healthz(client, db):
    assert client.get("/healthz").json() == {"status": "ok"}


def test_openapi_schema_is_served(client, db):
    res = client.get("/api/v1/schema/", HTTP_ACCEPT="application/vnd.oai.openapi+json")
    assert res.status_code == 200
    body = res.json()
    assert body["info"]["title"] == "Gym Platform API"
    assert "/api/v1/memberships/{id}/transitions/{transition}/" in body["paths"]
